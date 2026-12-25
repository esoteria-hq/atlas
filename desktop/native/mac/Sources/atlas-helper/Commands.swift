// Parses one request line and hands it to the command that answers it.
import Foundation

enum Commands {
    private static let offMain = AppCommands.names.union(ScreenCommands.names.subtracting(["watch-screen-input"])).union([
        "window-text", "clock", "capture-writing", "check-writing", "write-text", "undo-writing",
    ])
    /// Requests are answered here one at a time, in order (main.swift).
    static let requests = DispatchQueue(label: "atlas.helper.requests")

    static func runsOffMain(_ line: String) -> Bool {
        let request = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any]
        return (request?["cmd"] as? String).map(offMain.contains) ?? false
    }

    static func handle(_ line: String) -> [String: Any] {
        guard
            let object = try? JSONSerialization.jsonObject(with: Data(line.utf8)),
            let request = object as? [String: Any],
            let cmd = request["cmd"] as? String
        else { return failure("bad_request") }

        switch cmd {
        case "ping": return ["ok": true, "platform": "macos"]
        case "audio-inputs": return AudioInputs.reply()
        case "keys-suspend":
            guard let on = request["on"] as? NSNumber, CFGetTypeID(on) == CFBooleanGetTypeID() else { return failure("bad_request") }
            KeyTap.shared.suspend(on.boolValue)
            return ["ok": true]
        case "keys":
            guard
                let chord = Chord.parse(request["compose"]),
                let dictate = Chord.parseDictate(request["dictate"])
            else { return failure("bad_request") }
            return KeyTap.shared.arm(compose: chord, dictate: dictate)
        case "capture-writing", "check-writing", "write-text", "undo-writing":
            return Writing.handle(cmd, request)
        case "insert-text":
            guard let text = request["text"] as? String, !text.isEmpty else {
                return failure("bad_request")
            }
            guard request["target"] == nil || request["target"] is String else {
                return failure("bad_request")
            }
            return Typing.insert(text, target: request["target"] as? String)
        case "paste":
            guard request["target"] == nil || request["target"] is String else {
                return failure("bad_request")
            }
            return Typing.paste(target: request["target"] as? String)
        case "frontmost": return System.frontmost()
        case "activate":
            guard let pid = try? Fields(request).int("pid", in: 1...Int(Int32.max)) else {
                return failure("bad_request")
            }
            return System.activate(pid: pid_t(pid))
        case "clock": return ["ok": true, "now_ns": Clock.nowNs()]
        case "announce":
            guard
                let text = request["text"] as? String, !text.isEmpty,
                let priority = ((request["priority"] ?? "high") as? String).flatMap({ Announce.priorities[$0] })
            else { return failure("bad_request") }
            return Announce.post(text, priority: priority)
        case "secure-input": return System.secureInput()
        case "permissions":
            guard request["automation"] == nil || request["automation"] is [String] else {
                return failure("bad_request")
            }
            return System.permissions(
                request: request["request"], automationOf: request["automation"] as? [String] ?? [])
        case "capture":
            guard let blocked = Blocklist.parse(request["blocked"]) else {
                return failure("bad_request")
            }
            guard request["expected_app"] == nil || request["expected_app"] is String else {
                return failure("bad_request")
            }
            return Capture.take(blocked: blocked, expectedApp: request["expected_app"] as? String)
        case "window-text":
            guard let blocked = Blocklist.parse(request["blocked"]) else { return failure("bad_request") }
            var pid: pid_t?
            if request["pid"] != nil {
                guard let whole = try? Fields(request).int("pid", in: 1...Int(Int32.max)) else {
                    return failure("bad_request")
                }
                pid = pid_t(whole)
            }
            return WindowText.read(pid: pid, blocked: blocked)
        case "watch-focus":
            guard let on = request["on"] as? NSNumber, CFGetTypeID(on) == CFBooleanGetTypeID() else {
                return failure("bad_request")
            }
            return FocusWatch.shared.turn(on.boolValue)
        case "capture-selection":
            guard let target = request["target"] as? String, !target.isEmpty else {
                return failure("bad_request")
            }
            return Capture.selection(target: target)
        case "contacts-access":
            guard request["request"] == nil || request["request"] is Bool else { return failure("bad_request") }
            return ContactsBook.access(request: request["request"] as? Bool ?? false)
        case "contacts-find":
            guard
                let query = (request["query"] as? String)?.trimmingCharacters(in: .whitespaces),
                !query.isEmpty
            else { return failure("bad_request") }
            let limit = (request["limit"] as? Int).map { min(max($0, 1), 100) } ?? 10
            return ContactsBook.find(query, limit: limit)
        case "contacts-resolve":
            guard let handles = request["handles"] as? [String] else { return failure("bad_request") }
            return ContactsBook.resolve(handles)
        case _ where AppCommands.names.contains(cmd): return AppCommands.handle(cmd, request)
        case _ where ScreenCommands.names.contains(cmd): return ScreenCommands.handle(cmd, request)
        default: return failure("unknown_command")
        }
    }
}
