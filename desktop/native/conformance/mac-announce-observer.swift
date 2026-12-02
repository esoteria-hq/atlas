// Starts the helper, watches it for accessibility announcements as VoiceOver would, asks it to
// announce, and prints what was heard as one JSON line. VoiceOver itself is never turned on.
import ApplicationServices
import Foundation

let words = "Atlas conformance announcement"

func finish(_ fields: [String: Any]) -> Never {
    let line = try! JSONSerialization.data(withJSONObject: fields)
    print(String(decoding: line, as: UTF8.self))
    exit(0)
}

guard AXIsProcessTrusted() else { finish(["skip": "this terminal has no Accessibility grant to observe with"]) }

let helper = Process()
helper.executableURL = URL(fileURLWithPath: CommandLine.arguments[1])
let input = Pipe()
let output = Pipe()
helper.standardInput = input
helper.standardOutput = output
helper.standardError = FileHandle.nullDevice
try helper.run()

func ask(_ request: String) -> [String: Any] {
    input.fileHandleForWriting.write(Data((request + "\n").utf8))
    var line = Data()
    while true {
        let byte = output.fileHandleForReading.readData(ofLength: 1)
        if byte.isEmpty { return [:] }
        if byte == Data("\n".utf8) {
            let reply = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any] ?? [:]
            if reply["event"] == nil { return reply }
            line = Data()
        } else { line.append(byte) }
    }
}

guard ask(#"{"cmd":"ping"}"#)["ok"] as? Bool == true else { finish(["error": "the helper didn't answer ping"]) }

var observer: AXObserver?
let made = AXObserverCreateWithInfoCallback(helper.processIdentifier, { _, _, notification, info, _ in
    let fields = (info as NSDictionary?) as? [String: Any] ?? [:]
    finish([
        "notification": notification as String,
        "text": fields["AXAnnouncementKey"] as? String ?? "",
        "priority": fields["AXPriorityKey"] as? Int ?? -1,
    ])
}, &observer)
guard made == .success, let observer else { finish(["error": "no observer: \(made.rawValue)"]) }
let app = AXUIElementCreateApplication(helper.processIdentifier)
var added = AXObserverAddNotification(observer, app, "AXAnnouncementRequested" as CFString, nil)
let deadline = Date().addingTimeInterval(2)
while added != .success, Date() < deadline {
    Thread.sleep(forTimeInterval: 0.05)
    added = AXObserverAddNotification(observer, app, "AXAnnouncementRequested" as CFString, nil)
}
guard added == .success else {
    finish(["error": "the helper answers no accessibility client (AXError \(added.rawValue))"])
}
CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .defaultMode)

let reply = ask(#"{"cmd":"announce","text":"\#(words)","priority":"high"}"#)
guard reply["ok"] as? Bool == true else { finish(["error": "announce answered \(reply)"]) }
DispatchQueue.main.asyncAfter(deadline: .now() + 3) { finish(["error": "no announcement within 3 s"]) }
CFRunLoopRun()
