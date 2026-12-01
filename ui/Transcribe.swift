// Free speech to text with Apple's own recognizer, on this Mac only (requiresOnDeviceRecognition):
// nothing is downloaded or sent anywhere, and nothing stays in memory after it answers.
// Built by mini/helpers.py. Usage: mini-transcribe <file.wav>  ->  {"text": "..."} or {"error": "..."}
// Needs Speech Recognition permission (macOS asks once).

import Foundation
import Speech

func out(_ dict: [String: String]) -> Never {
    let data = try! JSONSerialization.data(withJSONObject: dict)
    print(String(data: data, encoding: .utf8)!)
    exit(0)
}

guard CommandLine.arguments.count > 1 else { out(["error": "usage: mini-transcribe file.wav"]) }
let url = URL(fileURLWithPath: CommandLine.arguments[1])

SFSpeechRecognizer.requestAuthorization { status in
    guard status == .authorized else {
        out(["error": "I need Speech Recognition permission. Allow it in System Settings, Privacy and Security, Speech Recognition."])
    }
    guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US")), recognizer.supportsOnDeviceRecognition else {
        out(["error": "on-device speech recognition isn't available on this Mac"])
    }
    let request = SFSpeechURLRecognitionRequest(url: url)
    request.requiresOnDeviceRecognition = true     // never online
    request.shouldReportPartialResults = false
    request.addsPunctuation = false
    recognizer.recognitionTask(with: request) { result, error in
        if let result = result, result.isFinal {
            out(["text": result.bestTranscription.formattedString])
        } else if let error = error {
            out(["error": error.localizedDescription])
        }
    }
}
RunLoop.main.run(until: Date(timeIntervalSinceNow: 30))
out(["error": "speech recognition took too long"])
