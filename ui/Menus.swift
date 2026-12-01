// The front app's menu bar for HOMEBASE: read it, click an item. Built by homebase/helpers.py.
// Needs Accessibility permission (System Settings > Privacy & Security > Accessibility).
//
//   homebase-menus list [--ask]              -> {"app": "Safari", "items": [["File", "New Window"], …]}
//                                               (--ask: show macOS's permission dialog if it's missing)
//   homebase-menus click "File" "New Window" -> {"clicked": true}
//
// Only enabled items are listed. Submenus go 3 levels deep (File > Export > Media…).

import AppKit
import ApplicationServices

func fail(_ text: String) -> Never {
    print(String(data: try! JSONSerialization.data(withJSONObject: ["error": text]), encoding: .utf8)!)
    exit(1)
}

func attr(_ el: AXUIElement, _ name: String) -> AnyObject? {
    var value: AnyObject?
    return AXUIElementCopyAttributeValue(el, name as CFString, &value) == .success ? value : nil
}

func children(_ el: AXUIElement) -> [AXUIElement] { attr(el, kAXChildrenAttribute) as? [AXUIElement] ?? [] }
func title(_ el: AXUIElement) -> String { (attr(el, kAXTitleAttribute) as? String ?? "").trimmingCharacters(in: .whitespaces) }
func enabled(_ el: AXUIElement) -> Bool { attr(el, kAXEnabledAttribute) as? Bool ?? true }

// Menu items under a menu bar item or a submenu, as (path, element).
func walk(_ el: AXUIElement, _ path: [String], _ out: inout [([String], AXUIElement)]) {
    for menu in children(el) {                       // the AXMenu holding the items
        for item in children(menu) {
            let name = title(item)
            if name.isEmpty || !enabled(item) { continue }   // separators, greyed-out items
            let sub = children(item)
            if sub.isEmpty || path.count >= 2 { out.append((path + [name], item)) }
            else { walk(item, path + [name], &out) }
        }
    }
}

let args = Array(CommandLine.arguments.dropFirst())
let ask = args.contains("--ask")
guard AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue(): ask] as CFDictionary) else {
    fail("I need Accessibility permission for that. Allow it in System Settings, Privacy and Security, Accessibility.")
}
guard let app = NSWorkspace.shared.frontmostApplication else { fail("no app is in front") }
let ax = AXUIElementCreateApplication(app.processIdentifier)
guard let bar = attr(ax, kAXMenuBarAttribute) else { fail("\(app.localizedName ?? "that app") has no menu bar") }
var items: [([String], AXUIElement)] = []
for top in children(bar as! AXUIElement).dropFirst() {    // skip the Apple menu
    walk(top, [title(top)], &items)
}

var reply: [String: Any] = [:]
if args.first == "list" {
    reply = ["app": app.localizedName ?? "", "items": items.map { $0.0 }]
} else if args.first == "click", args.count > 1 {
    let want = Array(args.dropFirst())
    guard let hit = items.first(where: { $0.0 == want }) else { fail("that menu item isn't there any more") }
    reply = ["clicked": AXUIElementPerformAction(hit.1, kAXPressAction as CFString) == .success]
} else {
    fail("usage: list | click <menu> <item>")
}
print(String(data: try! JSONSerialization.data(withJSONObject: reply), encoding: .utf8)!)
