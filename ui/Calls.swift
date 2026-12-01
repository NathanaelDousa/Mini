// Is a call going on? Built by mini/helpers.py; prints one line of JSON:
//   {"call": true, "app": "Zoom"}   or   {"call": false, "app": ""}
// A call = one of the call apps below is using the microphone right now (CoreAudio's
// per-process "is running input", macOS 14+). Mini's own use of the mic doesn't count.
// Needs no permission.

import AppKit
import CoreAudio

// Bundle id prefixes: helper processes (e.g. "com.tinyspeck.slackmacgap.helper") count too.
let callApps = [
    "com.apple.FaceTime": "FaceTime", "us.zoom": "Zoom", "com.microsoft.teams": "Microsoft Teams",
    "net.whatsapp": "WhatsApp", "desktop.WhatsApp": "WhatsApp", "com.hnc.Discord": "Discord",
    "com.tinyspeck.slackmacgap": "Slack",
]

func out(_ call: Bool, _ app: String) {
    let data = try! JSONSerialization.data(withJSONObject: ["call": call, "app": app])
    print(String(data: data, encoding: .utf8)!)
}

func callApp(_ bundle: String) -> String? {
    callApps.first { bundle.hasPrefix($0.key) }?.value
}

func get<T: BinaryInteger>(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector, _ empty: T) -> T {
    var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                             mElement: kAudioObjectPropertyElementMain)
    var value = empty
    var size = UInt32(MemoryLayout<T>.size)
    let status = withUnsafeMutableBytes(of: &value) { AudioObjectGetPropertyData(object, &address, 0, nil, &size, $0.baseAddress!) }
    return status == noErr ? value : empty
}

if #available(macOS 14.0, *) {
    var address = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyProcessObjectList,
                                             mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size)
    var processes = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &processes)
    for p in processes where get(p, kAudioProcessPropertyIsRunningInput, UInt32(0)) != 0 {
        let pid = get(p, kAudioProcessPropertyPID, pid_t(0))
        if let bundle = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier, let name = callApp(bundle) {
            out(true, name)
            exit(0)
        }
    }
    out(false, "")
} else {
    // Older macOS: no per-process view. A call app in front is the best guess.
    let front = NSWorkspace.shared.frontmostApplication?.bundleIdentifier ?? ""
    out(callApp(front) != nil, callApp(front) ?? "")
}
