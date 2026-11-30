// HOMEBASE menu bar icon: a tiny native app that talks to HOMEBASE over its local HTTP
// endpoint (homebase/server.py). It has no logic of its own: HOMEBASE does the work.
// Built by ./install.sh (choose the UI) with: xcrun swiftc -O ui/HomebaseMenu.swift

import AppKit

let env = ProcessInfo.processInfo.environment
let base = URL(string: env["HOMEBASE_URL"] ?? "http://127.0.0.1:8765")!
let token = env["HOMEBASE_TOKEN"] ?? ""
// Written into Info.plist by install.sh, so "Start HOMEBASE" knows where run.sh is.
let homebaseDir = Bundle.main.object(forInfoDictionaryKey: "HomebaseDir") as? String ?? ""

final class MenuApp: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    var status: [String: Any]?          // last /status reply; nil = HOMEBASE isn't running
    var timer: Timer?

    func applicationDidFinishLaunching(_ note: Notification) {
        menu.delegate = self
        item.menu = menu
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.refresh() }
        timer?.tolerance = 2            // lets macOS bundle wake-ups: saves energy
    }

    // MARK: talking to HOMEBASE

    func request(_ path: String, body: [String: Any]? = nil, done: (([String: Any]?) -> Void)? = nil) {
        var req = URLRequest(url: base.appendingPathComponent(path), timeoutInterval: 3)
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(token, forHTTPHeaderField: "X-Homebase-Token")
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
            self?.updateIcon()
        }
    }

    func run(_ text: String) {
        request("do", body: ["text": text]) { [weak self] _ in self?.refresh() }
    }

    // MARK: the icon and the menu

    func updateIcon() {
        let paused = status?["paused"] as? Bool ?? false
        let symbol = status == nil ? "waveform.slash" : paused ? "mic.slash" : "waveform"
        let image = NSImage(systemSymbolName: symbol, accessibilityDescription: "HOMEBASE")
        image?.isTemplate = true        // follows the light/dark menu bar
        item.button?.image = image
        item.button?.appearsDisabled = status == nil
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        refresh()                       // fresh data for next time; build from what we have now
        menu.removeAllItems()
        guard let s = status else {
            add("HOMEBASE isn't running", nil)
            add("Start HOMEBASE", #selector(startHomebase))
            menu.addItem(.separator())
            add("Quit menu bar icon", #selector(quit), key: "q")
            return
        }
        let paused = s["paused"] as? Bool ?? false
        let listening = s["listening"] as? Bool ?? false
        let wake = s["wake"] as? String ?? ""
        add(paused ? "Microphone off" : !listening ? "Typing mode"
            : wake.isEmpty ? "Listening" : "Listening for “\(wake)”", nil)
        if listening || paused {
            add(paused ? "Turn microphone on" : "Pause microphone", #selector(togglePause), key: "p")
        }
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
        add("Quit menu bar icon", #selector(quit), key: "q")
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

    @objc func runMode(_ sender: NSMenuItem) {
        if let name = sender.representedObject as? String { run(name) }
    }

    @objc func typeCommand() {
        let alert = NSAlert()
        alert.messageText = "HOMEBASE"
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

    @objc func startHomebase() {
        // With autostart on, ask launchd to (re)start it; otherwise run it ourselves.
        let plist = NSString("~/Library/LaunchAgents/com.homebase.assistant.plist").expandingTildeInPath
        let p = Process()
        if FileManager.default.fileExists(atPath: plist) {
            p.executableURL = URL(fileURLWithPath: "/bin/launchctl")
            p.arguments = ["kickstart", "-k", "gui/\(getuid())/com.homebase.assistant"]
        } else {
            p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = ["-c", "cd \"$0\" && ./run.sh >> homebase.log 2>&1", homebaseDir]
        }
        try? p.run()
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in self?.refresh() }
    }

    @objc func quit() {
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)      // menu bar only: no Dock icon, no app switcher entry
let delegate = MenuApp()
app.delegate = delegate
app.run()
