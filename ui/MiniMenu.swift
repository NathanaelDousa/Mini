// Mini.app: the menu bar icon, and the host of Mini itself. It starts the Python backend (run.sh)
// as its child and restarts it if it stops, so macOS asks for the microphone, automation and
// reminders for "Mini" (not Terminal). It talks to Mini over its local HTTP endpoint (mini/server.py).
// Built by ./ui/build.sh into ~/Applications/Mini.app.
//   Mini --login on|off   start Mini at login (a login item), or not (used by ./autostart.sh)

import AppKit
import AVFoundation
import Carbon
import ServiceManagement

let env = ProcessInfo.processInfo.environment
let base = URL(string: env["MINI_URL"] ?? "http://127.0.0.1:8765")!
let token = env["MINI_TOKEN"] ?? ""
// Written into Info.plist by install.sh, so "Start Mini" knows where run.sh is.
let miniDir = Bundle.main.object(forInfoDictionaryKey: "MiniDir") as? String ?? ""
let brewInstall = FileManager.default.fileExists(atPath: miniDir + "/.homebrew")
// Where mini.log goes: next to your settings (run.sh picks the same folder).
let dataDir = env["MINI_DATA"] ?? (brewInstall ? NSHomeDirectory() + "/Library/Application Support/Mini" : miniDir)

// Push to talk: a shortcut like "option+m" -> (key code, Carbon modifiers, "⌥M"). Carbon hot keys
// report both press and release and need no permission (unlike watching every key press).
func parseShortcut(_ text: String) -> (UInt32, UInt32, String)? {
    let keys: [String: Int] = [
        "a": kVK_ANSI_A, "b": kVK_ANSI_B, "c": kVK_ANSI_C, "d": kVK_ANSI_D, "e": kVK_ANSI_E, "f": kVK_ANSI_F,
        "g": kVK_ANSI_G, "h": kVK_ANSI_H, "i": kVK_ANSI_I, "j": kVK_ANSI_J, "k": kVK_ANSI_K, "l": kVK_ANSI_L,
        "m": kVK_ANSI_M, "n": kVK_ANSI_N, "o": kVK_ANSI_O, "p": kVK_ANSI_P, "q": kVK_ANSI_Q, "r": kVK_ANSI_R,
        "s": kVK_ANSI_S, "t": kVK_ANSI_T, "u": kVK_ANSI_U, "v": kVK_ANSI_V, "w": kVK_ANSI_W, "x": kVK_ANSI_X,
        "y": kVK_ANSI_Y, "z": kVK_ANSI_Z, "0": kVK_ANSI_0, "1": kVK_ANSI_1, "2": kVK_ANSI_2, "3": kVK_ANSI_3,
        "4": kVK_ANSI_4, "5": kVK_ANSI_5, "6": kVK_ANSI_6, "7": kVK_ANSI_7, "8": kVK_ANSI_8, "9": kVK_ANSI_9,
        "space": kVK_Space, "return": kVK_Return, "tab": kVK_Tab,
        "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4, "f5": kVK_F5, "f6": kVK_F6,
        "f7": kVK_F7, "f8": kVK_F8, "f9": kVK_F9, "f10": kVK_F10, "f11": kVK_F11, "f12": kVK_F12]
    let mods: [String: (Int, String)] = [
        "control": (controlKey, "⌃"), "ctrl": (controlKey, "⌃"), "option": (optionKey, "⌥"), "opt": (optionKey, "⌥"),
        "alt": (optionKey, "⌥"), "shift": (shiftKey, "⇧"), "command": (cmdKey, "⌘"), "cmd": (cmdKey, "⌘")]
    var parts = text.lowercased().split(separator: "+").map { $0.trimmingCharacters(in: .whitespaces) }
    guard let last = parts.popLast(), let code = keys[last] else { return nil }
    var flags = 0, shown = ""
    for name in ["control", "ctrl", "option", "opt", "alt", "shift", "command", "cmd"] where parts.contains(name) {
        if flags & mods[name]!.0 == 0 { flags |= mods[name]!.0; shown += mods[name]!.1 }
    }
    guard parts.allSatisfy({ mods[$0] != nil }), flags != 0 || last.hasPrefix("f") else { return nil }
    return (UInt32(code), UInt32(flags), shown + (last.count == 1 ? last.uppercased() : last.capitalized))
}

final class MenuApp: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    var status: [String: Any]?          // last /status reply; nil = Mini isn't running
    var timer: Timer?
    var live: Timer?
    var state = ""                      // "listening" (talk now, no wake word), "talking" or ""
    var hotKey: EventHotKeyRef?
    var shortcut = ""                   // the push-to-talk setting we registered ("option+m")
    var shortcutNote = ""               // for the menu: "Hold ⌥M to talk" or what went wrong
    var backend: Process?               // Mini itself (run.sh), started by us
    var restarts = 0                    // in a row without Mini answering: waits longer each time
    var quitting = false

    func applicationDidFinishLaunching(_ note: Notification) {
        // Ask for the microphone as "Mini" first (once; later it answers right away), then start Mini.
        AVCaptureDevice.requestAccess(for: .audio) { _ in
            DispatchQueue.main.async { self.startBackend() }
        }
        menu.delegate = self
        item.menu = menu
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.refresh() }
        timer?.tolerance = 2            // lets macOS bundle wake-ups: saves energy
        var events = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                      EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        InstallEventHandler(GetApplicationEventTarget(), { _, event, me in
            let app = Unmanaged<MenuApp>.fromOpaque(me!).takeUnretainedValue()
            app.request("listen", body: ["down": GetEventKind(event) == UInt32(kEventHotKeyPressed)])
            return noErr
        }, 2, &events, Unmanaged.passUnretained(self).toOpaque(), nil)
        // What Mini is doing right now (a tiny reply), so the icon shows when you can just talk.
        live = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in self?.refreshState() }
        live?.tolerance = 0.2
    }

    // MARK: running Mini

    func startBackend() {
        guard backend == nil, !quitting, !miniDir.isEmpty else { return }
        // Any answer (even "bad token") means Mini already runs, e.g. ./run.sh in a terminal:
        // don't start a second one on the same mic.
        URLSession.shared.dataTask(with: URLRequest(url: base.appendingPathComponent("status"), timeoutInterval: 2)) { _, response, _ in
            DispatchQueue.main.async { if response == nil { self.spawnBackend() } }
        }.resume()
    }

    func spawnBackend() {
        guard backend == nil, !quitting else { return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: miniDir + "/run.sh")
        p.currentDirectoryURL = URL(fileURLWithPath: miniDir)
        p.environment = env.merging([
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",   // apps get a bare PATH
            "MINI_LOGIN": SMAppService.mainApp.status == .enabled ? "on" : "off",       // for the panel's health check
        ]) { _, ours in ours }
        let logPath = dataDir + "/mini.log"
        try? FileManager.default.createDirectory(atPath: dataDir, withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: logPath) { FileManager.default.createFile(atPath: logPath, contents: nil) }
        if let log = FileHandle(forWritingAtPath: logPath) {
            log.seekToEndOfFile()
            p.standardOutput = log
            p.standardError = log
        }
        p.terminationHandler = { _ in DispatchQueue.main.async { self.backendStopped() } }
        do {
            try p.run()
            self.backend = p
        } catch {
            NSLog("Mini: couldn't start \(miniDir)/run.sh: \(error)")
        }
    }

    func backendStopped() {
        backend = nil
        guard !quitting else { return }
        restarts += 1                   // a crash loop backs off: 2 s, 4 s, … up to a minute
        DispatchQueue.main.asyncAfter(deadline: .now() + min(60, 2 * Double(restarts))) { [weak self] in
            self?.startBackend()
        }
    }

    func applicationWillTerminate(_ note: Notification) {
        quitting = true
        if let p = backend, p.isRunning {
            p.terminate()
            p.waitUntilExit()
        }
    }

    // MARK: talking to Mini

    func request(_ path: String, body: [String: Any]? = nil, done: (([String: Any]?) -> Void)? = nil) {
        var req = URLRequest(url: base.appendingPathComponent(path), timeoutInterval: 3)
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(token, forHTTPHeaderField: "X-Mini-Token")
        if let body = body {
            req.httpMethod = "POST"
            req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        }
        URLSession.shared.dataTask(with: req) { data, response, _ in
            let ok = (response as? HTTPURLResponse)?.statusCode == 200
            let json = ok ? data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } : nil
            DispatchQueue.main.async { done?(json) }
        }.resume()
    }

    func refresh() {
        request("status") { [weak self] json in
            self?.status = json
            if json != nil { self?.restarts = 0 }
            self?.updateIcon()
            if let s = json?["push_to_talk"] as? String { self?.setShortcut(s) }
        }
    }

    func setShortcut(_ text: String) {
        guard text != shortcut else { return }
        if let h = hotKey { UnregisterEventHotKey(h) }
        hotKey = nil
        shortcut = text
        shortcutNote = ""
        guard !text.isEmpty else { return }
        guard let (code, flags, shown) = parseShortcut(text) else {
            shortcutNote = "Push to talk: can't read “\(text)”"
            return
        }
        let id = EventHotKeyID(signature: OSType(0x4D494E49), id: 1)     // "MINI"
        let ok = RegisterEventHotKey(code, flags, id, GetApplicationEventTarget(), 0, &hotKey) == noErr
        shortcutNote = ok ? "Hold \(shown) to talk" : "Push to talk: \(shown) is taken by another app"
    }

    func refreshState() {
        guard status != nil else { return }
        request("setup") { [weak self] json in
            let s = json?["state"] as? String ?? ""
            if s != self?.state {
                self?.state = s
                self?.updateIcon()
            }
        }
    }

    func run(_ text: String) {
        request("do", body: ["text": text]) { [weak self] _ in self?.refresh() }
    }

    // MARK: the icon and the menu

    func updateIcon() {
        let paused = status?["paused"] as? Bool ?? false
        let inCall = !(status?["call"] as? String ?? "").isEmpty
        let symbol = status == nil ? "waveform.slash" : paused ? "mic.slash" : inCall ? "phone"
            : state == "listening" ? "ear.fill" : state == "talking" ? "speaker.wave.2.fill" : "waveform"
        let image = NSImage(systemSymbolName: symbol, accessibilityDescription: "Mini")
        image?.isTemplate = true        // follows the light/dark menu bar
        item.button?.image = image
        item.button?.appearsDisabled = status == nil
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        refresh()                       // fresh data for next time; build from what we have now
        menu.removeAllItems()
        guard let s = status else {
            add("Mini isn't running", nil)
            add("Start Mini", #selector(startMini))
            menu.addItem(.separator())
            add("Quit Mini", #selector(quit), key: "q")
            return
        }
        let paused = s["paused"] as? Bool ?? false
        let listening = s["listening"] as? Bool ?? false
        let wake = s["wake"] as? String ?? ""
        let call = s["call"] as? String ?? ""
        add(paused ? "Microphone off" : !listening ? "Typing mode" : !call.isEmpty ? "In a call (\(call)): wake word resting"
            : wake.isEmpty ? "Listening" : "Listening for “\(wake)”", nil)
        if listening || paused {
            add(paused ? "Turn microphone on" : "Pause microphone", #selector(togglePause), key: "p")
        }
        if !call.isEmpty && listening && !paused { add("Not in a call? Turn the wake word back on", #selector(notInCall)) }
        if !shortcutNote.isEmpty { add(shortcutNote, nil) }
        menu.addItem(.separator())

        let modes = NSMenu()
        for c in s["commands"] as? [[String: Any]] ?? [] {
            let name = c["name"] as? String ?? ""
            let m = NSMenuItem(title: name.capitalized, action: #selector(runMode(_:)), keyEquivalent: "")
            m.target = self
            m.representedObject = name
            m.toolTip = c["say"] as? String
            modes.addItem(m)
        }
        let modesItem = NSMenuItem(title: "Modes", action: nil, keyEquivalent: "")
        modesItem.submenu = modes
        menu.addItem(modesItem)
        add("Type a command…", #selector(typeCommand), key: "t")

        let reminders = s["reminders"] as? [[String: Any]] ?? []
        if !reminders.isEmpty {
            menu.addItem(.separator())
            add("Reminders", nil)
            let fmt = DateFormatter()
            fmt.timeStyle = .short
            for r in reminders.prefix(5) {
                let due = Date(timeIntervalSince1970: r["due"] as? Double ?? 0)
                add("  \(fmt.string(from: due))  \(r["message"] as? String ?? "")", nil)
            }
        }
        menu.addItem(.separator())
        add("Open panel", #selector(openPanel), key: "o")
        add("Quit Mini", #selector(quit), key: "q")
    }

    func add(_ title: String, _ action: Selector?, key: String = "") {
        let m = NSMenuItem(title: title, action: action, keyEquivalent: key)
        m.target = self
        m.isEnabled = action != nil
        menu.addItem(m)
    }

    // MARK: actions

    @objc func togglePause() {
        let paused = status?["paused"] as? Bool ?? false
        request("pause", body: ["paused": !paused]) { [weak self] _ in self?.refresh() }
    }

    @objc func notInCall() {
        request("call", body: ["ignore": true]) { [weak self] _ in self?.refresh() }
    }

    @objc func runMode(_ sender: NSMenuItem) {
        if let name = sender.representedObject as? String { run(name) }
    }

    @objc func typeCommand() {
        let alert = NSAlert()
        alert.messageText = "Mini"
        alert.informativeText = "Type a command, like “work mode” or “ask how tall is the Eiffel Tower”."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        alert.accessoryView = field
        alert.addButton(withTitle: "Run")
        alert.addButton(withTitle: "Cancel")
        alert.window.initialFirstResponder = field
        NSApp.activate(ignoringOtherApps: true)
        if alert.runModal() == .alertFirstButtonReturn, !field.stringValue.isEmpty {
            run(field.stringValue)
        }
    }

    @objc func openPanel() {
        NSWorkspace.shared.open(base)
    }

    @objc func startMini() {
        restarts = 0
        startBackend()
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in self?.refresh() }
    }

    @objc func quit() {
        NSApp.terminate(nil)
    }
}

// Mini --login on|off: register or remove the login item, then exit (no menu bar icon).
if let i = CommandLine.arguments.firstIndex(of: "--login"), i + 1 < CommandLine.arguments.count {
    let on = CommandLine.arguments[i + 1] == "on"
    do {
        if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() }
        print(on ? "✅ Mini starts when you log in." : "Mini no longer starts at login.")
        exit(0)
    } catch {
        if !on && SMAppService.mainApp.status != .enabled { exit(0) }      // wasn't on: nothing to undo
        print("Couldn't change the login item: \(error.localizedDescription). Add Mini in System Settings → General → Login Items.")
        exit(1)
    }
}

// Quit cleanly on `pkill Mini` too (an update): Mini itself stops with us.
signal(SIGTERM, SIG_IGN)
let sigterm = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
sigterm.setEventHandler { NSApp.terminate(nil) }
sigterm.resume()

let app = NSApplication.shared
app.setActivationPolicy(.accessory)      // menu bar only: no Dock icon, no app switcher entry
let delegate = MenuApp()
app.delegate = delegate
app.run()
