// What main checks around a take or a capture: the front app, secure input, and the grants.
import AppKit
import ApplicationServices
import Carbon
import IOKit.hid

enum System {
    /// The front app, and `window_bounds`: the window `capture` would picture, where the capsule
    /// opens. Asked at key-down before the microphone opens, so a hung app's window is given up
    /// after `frontWindowWait` rather than read for the 1 s Accessibility allows.
    static func frontmost() -> [String: Any] {
        guard let app = NSWorkspace.shared.frontmostApplication else {
            return failure("no_frontmost_app")
        }
        var reply = describe(app)
        if let frame = FrontWindow.frame(pid: app.processIdentifier, within: frontWindowWait) {
            reply["window_bounds"] = wireBounds(frame)
        }
        return reply
    }

    static let frontWindowWait: DispatchTimeInterval = .milliseconds(50)

    /// Asks macOS to make the running app `pid` the active app, as a click on it would. `activated`:
    /// whether macOS took the request.
    static func activate(pid: pid_t) -> [String: Any] {
        guard let app = NSRunningApplication(processIdentifier: pid) else {
            return failure("app_not_running")
        }
        return ["ok": true, "activated": app.activate(options: [])]
    }

    /// `ok`, `app`, `pid` and `bundle_id` (when known): the start of `frontmost` and `capture`.
    static func describe(_ app: NSRunningApplication) -> [String: Any] {
        var reply: [String: Any] = [
            "ok": true,
            "app": app.localizedName ?? app.bundleIdentifier ?? "",
            "pid": Int(app.processIdentifier),
        ]
        if let bundleId = app.bundleIdentifier { reply["bundle_id"] = bundleId }
        return reply
    }

    /// On while a password field (or anything calling EnableSecureEventInput) owns the keyboard.
    static var secureInputEnabled: Bool { IsSecureEventInputEnabled() }

    static func secureInput() -> [String: Any] {
        ["ok": true, "enabled": secureInputEnabled, "screen_recording": CGPreflightScreenCaptureAccess()]
    }

    /// A failed screenshot may contradict this process's cached preflight. Ask the existing
    /// fresh-process entry point; a timeout or malformed reply is unknown, never a denial.
    static func screenRecordingNow() -> Bool? {
        guard let executable = Bundle.main.executableURL else { return nil }
        let process = Process()
        let output = Pipe()
        process.executableURL = executable
        process.arguments = ["permissions-now"]
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        let exited = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in exited.signal() }
        guard (try? process.run()) != nil else { return nil }
        guard exited.wait(timeout: .now() + .seconds(3)) == .success else {
            process.terminate()
            return nil
        }
        guard process.terminationStatus == 0,
            let reply = try? JSONSerialization.jsonObject(with: output.fileHandleForReading.readDataToEndOfFile())
                as? [String: Any], reply["ok"] as? Bool == true
        else { return nil }
        return reply["screen_recording"] as? Bool
    }

    /// Reports every grant; `request` shows the system prompt for one of them first.
    /// `automation` holds only the apps `automationOf` names, by bundle id, never asking: macOS
    /// can take seconds to answer one, so a read asks only for what its caller shows.
    /// TCC attributes them to the app that spawned the helper (Atlas).
    static func permissions(request: Any?, automationOf: [String] = []) -> [String: Any] {
        switch request as? String {
        case "accessibility":
            let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue(): true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(options)
            _ = CGRequestPostEventAccess()
        case "input_monitoring":
            _ = IOHIDRequestAccess(kIOHIDRequestTypeListenEvent)
        case "screen_recording":
            _ = CGRequestScreenCaptureAccess()
        case "meeting_audio":
            MeetingAudioAccess.request()
        case nil where request == nil:
            break
        default:
            return failure("bad_request")
        }
        var automationNow: [String: String] = [:]
        for bundleId in automationOf { automationNow[bundleId] = automation(bundleId) }
        return [
            "ok": true,
            "accessibility": AXIsProcessTrusted() && CGPreflightPostEventAccess(),
            "input_monitoring":
                IOHIDCheckAccess(kIOHIDRequestTypeListenEvent) == kIOHIDAccessTypeGranted,
            "screen_recording": CGPreflightScreenCaptureAccess(),
            "meeting_audio": MeetingAudioAccess.status(),
            "contacts": ContactsBook.status(),
            "automation": automationNow,
        ]
    }

    /// Whether Atlas may send Apple events to the app `bundleId`, never asking: "granted",
    /// "denied", "not_asked", or "not_running" (macOS can only tell for a running app).
    static func automation(_ bundleId: String) -> String {
        var target = AEAddressDesc()
        let id = Array(bundleId.utf8)
        guard AECreateDesc(DescType(typeApplicationBundleID), id, id.count, &target) == noErr else {
            return "not_running"
        }
        defer { AEDisposeDesc(&target) }
        switch AEDeterminePermissionToAutomateTarget(&target, typeWildCard, typeWildCard, false) {
        case noErr: return "granted"
        case OSStatus(errAEEventNotPermitted): return "denied"
        case OSStatus(errAEEventWouldRequireUserConsent): return "not_asked"
        default: return "not_running"
        }
    }
}
