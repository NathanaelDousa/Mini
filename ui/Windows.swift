// Displays and app windows for HOMEBASE: which screen an app is on, and moving it to another.
// Built by homebase/helpers.py. Moving needs Accessibility permission (like ui/Menus.swift).
//
//   homebase-windows where "Spotify" "Adobe Photoshop 2026"   -> {"screens": 2, "apps": {"Spotify": 2}}
//   homebase-windows move [--wait 60] "Spotify" 2 "Photoshop" 1 -> {"screens": 2, "moved": ["Spotify"], "skipped": [...]}
//
// Screen 1 is the main display (the one with the menu bar), then the others from left to right.
// `move` waits (up to --wait seconds, default 60) for each app to show a window, so it can run
// right after opening the apps. A screen that isn't connected is skipped, not an error.

import AppKit
import ApplicationServices

func out(_ reply: [String: Any]) -> Never {
    print(String(data: try! JSONSerialization.data(withJSONObject: reply), encoding: .utf8)!)
    exit(0)
}

func attr(_ el: AXUIElement, _ name: String) -> AnyObject? {
    var value: AnyObject?
    return AXUIElementCopyAttributeValue(el, name as CFString, &value) == .success ? value : nil
}

// Stable numbers: main display first, then left to right (top to bottom on a tie).
let main = NSScreen.screens.first!
let screens = [main] + NSScreen.screens.dropFirst().sorted { ($0.frame.minX, -$0.frame.maxY) < ($1.frame.minX, -$1.frame.maxY) }
// The AX API measures from the main display's top-left corner, y going down; AppKit from its bottom-left, y up.
func flip(_ r: CGRect) -> CGRect { CGRect(x: r.minX, y: main.frame.maxY - r.maxY, width: r.width, height: r.height) }

// An app by its .app file name (what HOMEBASE uses) or the name it shows.
func app(_ name: String) -> NSRunningApplication? {
    NSWorkspace.shared.runningApplications.first {
        $0.bundleURL?.deletingPathExtension().lastPathComponent.lowercased() == name.lowercased()
            || $0.localizedName?.lowercased() == name.lowercased()
    }
}

func mainWindow(_ name: String) -> AXUIElement? {
    guard let a = app(name) else { return nil }
    let ax = AXUIElementCreateApplication(a.processIdentifier)
    if let w = attr(ax, kAXMainWindowAttribute) { return (w as! AXUIElement) }
    return (attr(ax, kAXWindowsAttribute) as? [AXUIElement])?.first
}

func frame(_ w: AXUIElement) -> CGRect? {
    guard let p = attr(w, kAXPositionAttribute), let s = attr(w, kAXSizeAttribute) else { return nil }
    var point = CGPoint.zero, size = CGSize.zero
    AXValueGetValue(p as! AXValue, .cgPoint, &point)
    AXValueGetValue(s as! AXValue, .cgSize, &size)
    return CGRect(origin: point, size: size)
}

// Number of the screen showing most of the window.
func screenOf(_ w: AXUIElement) -> Int? {
    guard let f = frame(w) else { return nil }
    let areas = screens.map { s -> CGFloat in let r = flip(s.frame).intersection(f); return r.isNull ? 0 : r.width * r.height }
    return areas.max().flatMap { $0 > 0 ? areas.firstIndex(of: $0)! + 1 : nil }
}

// Same size (shrunk to fit), centred on the screen's usable area (below the menu bar, beside the Dock).
func move(_ w: AXUIElement, to n: Int) {
    guard var f = frame(w) else { return }
    let area = flip(screens[n - 1].visibleFrame)
    f.size = CGSize(width: min(f.width, area.width), height: min(f.height, area.height))
    var origin = CGPoint(x: area.midX - f.width / 2, y: area.midY - f.height / 2), size = f.size
    AXUIElementSetAttributeValue(w, kAXPositionAttribute as CFString, AXValueCreate(.cgPoint, &origin)!)
    AXUIElementSetAttributeValue(w, kAXSizeAttribute as CFString, AXValueCreate(.cgSize, &size)!)
    AXUIElementSetAttributeValue(w, kAXPositionAttribute as CFString, AXValueCreate(.cgPoint, &origin)!)  // again: some apps move it while resizing
}

var args = Array(CommandLine.arguments.dropFirst())
let command = args.isEmpty ? "" : args.removeFirst()
if !AXIsProcessTrusted() {
    out(["error": "I need Accessibility permission to move windows. Allow it in System Settings, Privacy and Security, Accessibility."])
}

if command == "where" {
    var found: [String: Int] = [:]
    for name in args { if let w = mainWindow(name), let n = screenOf(w) { found[name] = n } }
    out(["screens": screens.count, "apps": found])
}

guard command == "move" else { out(["error": "usage: where <app>… | move [--wait seconds] <app> <screen>…"]) }
var wait = 60.0
if args.first == "--wait", args.count > 1 { wait = Double(args[1]) ?? wait; args.removeFirst(2) }
var todo: [(String, Int)] = stride(from: 0, to: args.count - 1, by: 2).map { (args[$0], Int(args[$0 + 1]) ?? 0) }
var moved: [String] = [], skipped = todo.filter { !(1...screens.count).contains($0.1) }.map { $0.0 }
todo.removeAll { skipped.contains($0.0) }
let deadline = Date().addingTimeInterval(wait)
while !todo.isEmpty && Date() < deadline {
    todo.removeAll { name, n in
        guard let w = mainWindow(name) else { return false }          // not open yet: try again soon
        if screenOf(w) != n { move(w, to: n) }
        moved.append(name)
        return true
    }
    if !todo.isEmpty { Thread.sleep(forTimeInterval: 0.5) }
}
out(["screens": screens.count, "moved": moved, "skipped": skipped + todo.map { $0.0 }])
