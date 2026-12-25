// Compose's `capture`: the front app, its window's title and picture, a browser tab's URL and the highlighted text.
import AppKit

/// Where no picture is taken: password managers and vault pages. `apps` match the front app's name
/// by lowercase prefix ("1Password 8" is "1password") or its bundle id exactly; `hosts` match the
/// tab's host or any subdomain of it.
struct Blocklist {
    static let none = Blocklist(apps: [], hosts: [])

    let apps: [String]
    let hosts: [String]

    /// `{"apps"?: [String], "hosts"?: [String]}`, or empty when absent; nil means bad_request.
    static func parse(_ value: Any?) -> Blocklist? {
        guard let value else { return Blocklist.none }
        guard
            let object = value as? [String: Any],
            let apps = strings(object["apps"]),
            let hosts = strings(object["hosts"])
        else { return nil }
        return Blocklist(apps: apps.map { $0.lowercased() }, hosts: hosts.map { $0.lowercased() })
    }

    private static func strings(_ value: Any?) -> [String]? {
        guard let value else { return [] }
        return value as? [String]
    }

    func blocks(_ app: NSRunningApplication, url: String?) -> Bool {
        blocksApp(app) || blocksHost(of: url)
    }

    func blocksApp(_ app: NSRunningApplication) -> Bool {
        let name = app.localizedName?.lowercased() ?? ""
        let bundleId = app.bundleIdentifier?.lowercased()
        return apps.contains { (!name.isEmpty && name.hasPrefix($0)) || bundleId == $0 }
    }

    func blocksHost(of url: String?) -> Bool {
        guard let host = url.flatMap({ URL(string: $0)?.host }) else { return false }
        return blocksHost(host)
    }

    func blocksHost(_ host: String) -> Bool {
        var host = host.lowercased()
        while host.hasSuffix(".") { host.removeLast() }
        return hosts.contains { host == $0 || host.hasSuffix("." + $0) }
    }
}

enum Capture {
    private struct SelectionPolicy {
        let target: String
        let blocked: Blocklist
    }
    private static var selectionPolicy: SelectionPolicy?

    /// Everything known about what's in front; an absent field is unknown. The picture is
    /// `image`, or `no_image` names why not.
    static func take(blocked: Blocklist, expectedApp: String? = nil) -> [String: Any] {
        Target.clear()
        selectionPolicy = nil
        guard let app = NSWorkspace.shared.frontmostApplication else {
            return failure("no_frontmost_app")
        }
        let pid = app.processIdentifier
        if let expectedApp, expectedApp != (app.localizedName ?? app.bundleIdentifier ?? "") {
            return failure("target_changed")
        }
        var reply = System.describe(app)
        if System.secureInputEnabled {
            reply["no_image"] = "secure_input"
            return reply
        }
        if let reason = Browsers.captureRefusal(
            bundleId: app.bundleIdentifier, title: nil, saysPrivate: false, scanCompleted: true
        ) {
            reply["no_image"] = reason
            return reply
        }
        if blocked.blocksApp(app) {
            reply["no_image"] = "blocked_app"
            return reply
        }
        let isBrowser = Browsers.isSupported(app.bundleIdentifier)
        if isBrowser { BrowserControls.expose(app) }
        let window = FrontWindow(pid: pid)
        if let reason = privacyRefusal(app, window: window, blocked: blocked) {
            return refused(reason, app: app)
        }
        let url = isBrowser ? window.tabURL() : nil
        let secureInput = System.secureInputEnabled
        if secureInput || blocked.blocks(app, url: url) {
            reply["no_image"] = secureInput ? "secure_input" : "blocked_app"
            return reply
        }
        if let title = window.title { reply["title"] = title }
        if let url { reply["url"] = url }
        let selectionTarget = Target.remember(pid: pid, window: window, url: url, browser: isBrowser)
        let target = selectionTarget.flatMap { Target.field(for: $0) != nil ? $0 : nil }
        if let selection = Selection.read(pid: pid, copyIfEmpty: isBrowser) {
            reply["selection"] = selection
        }
        if let reason = privacyRefusal(app, window: FrontWindow(pid: pid), blocked: blocked) {
            return refused(reason, app: app)
        }
        let (picture, pictured) = picture(of: window, pid: pid)
        // The checks above read the window Accessibility names. With another at the same frame the
        // picture may be of that one, which in a browser can be a private window.
        if isBrowser, pictured?.unique == false,
            let reason = privacyRefusal(app, beside: window, blocked: blocked)
        {
            return refused(reason, app: app)
        }
        let currentWindow = FrontWindow(pid: pid)
        if let reason = privacyRefusal(app, window: currentWindow, blocked: blocked) {
            return refused(reason, app: app)
        }
        let sameWindow: Bool
        if let original = window.pictured, let current = currentWindow.pictured {
            sameWindow = CFEqual(original, current)
        } else {
            sameWindow = window.pictured == nil && currentWindow.pictured == nil
        }
        guard NSWorkspace.shared.frontmostApplication?.processIdentifier == pid,
            System.secureInputEnabled == secureInput, sameWindow, !isBrowser || currentWindow.tabURL() == url,
            selectionTarget.map({ Target.selectionPID(for: $0) != nil }) ?? true
        else {
            Target.clear()
            return failure("target_changed")
        }
        if let pictured {
            guard let frame = currentWindow.frame, frame == window.frame,
                let current = WindowPicture.match(pid: pid, frame: frame), current == pictured
            else {
                Target.clear()
                return failure("target_changed")
            }
        }
        if let selectionTarget {
            Target.noteSelection(selectionTarget, reply["selection"] as? String)
            reply["selection_target"] = selectionTarget
            selectionPolicy = SelectionPolicy(target: selectionTarget, blocked: blocked)
        }
        if let target { reply["target"] = target }
        return reply.merging(picture) { _, new in new }
    }

    private static func privacyRefusal(
        _ app: NSRunningApplication, window: FrontWindow, blocked: Blocklist
    ) -> String? {
        let isBrowser = Browsers.isSupported(app.bundleIdentifier)
        let controls = isBrowser ? BrowserControls(scanning: window.pictured) : nil
        if let reason = Browsers.captureRefusal(
            bundleId: app.bundleIdentifier, title: window.title,
            saysPrivate: controls?.saysPrivate ?? false, scanCompleted: controls?.completed ?? false
        ) { return reason }
        if blocked.blocksHost(of: isBrowser ? window.tabURL() : nil)
            || controls?.hosts.contains(where: blocked.blocksHost) == true
        { return "blocked_app" }
        return nil
    }

    /// Why another of a browser's windows at `window`'s frame keeps the picture from being taken.
    private static func privacyRefusal(
        _ app: NSRunningApplication, beside window: FrontWindow, blocked: Blocklist
    ) -> String? {
        let element = Accessibility.application(app.processIdentifier)
        for other in Accessibility.elements(element, kAXWindowsAttribute) {
            if let pictured = window.pictured, CFEqual(other, pictured) { continue }
            guard let frame = window.frame, let its = Accessibility.frame(other) else {
                return "private_window"
            }
            guard frame.insetBy(dx: -1, dy: -1).contains(its) && its.insetBy(dx: -1, dy: -1).contains(frame)
            else { continue }
            let controls = BrowserControls(scanning: other)
            if let reason = Browsers.captureRefusal(
                bundleId: app.bundleIdentifier, title: Accessibility.string(other, kAXTitleAttribute),
                saysPrivate: controls.saysPrivate, scanCompleted: controls.completed
            ) { return reason }
            if controls.hosts.contains(where: blocked.blocksHost) { return "blocked_app" }
        }
        return nil
    }

    private static func refused(_ reason: String, app: NSRunningApplication) -> [String: Any] {
        Target.clear()
        selectionPolicy = nil
        return System.describe(app).merging(["no_image": reason]) { _, new in new }
    }

    static func selection(target: String) -> [String: Any] {
        guard let policy = selectionPolicy, policy.target == target,
            let pid = Target.selectionPID(for: target), let app = NSRunningApplication(processIdentifier: pid),
            privacyRefusal(app, window: FrontWindow(pid: pid), blocked: policy.blocked) == nil
        else { return changedTarget() }
        let text = Selection.read(
            pid: pid, copyIfEmpty: Browsers.isSupported(app.bundleIdentifier))
        guard Target.selectionPID(for: target) != nil,
            privacyRefusal(app, window: FrontWindow(pid: pid), blocked: policy.blocked) == nil
        else { return changedTarget() }
        Target.noteSelection(target, text)
        return text.map { ["ok": true, "selection": $0] } ?? ["ok": true]
    }

    private static func changedTarget() -> [String: Any] {
        Target.clear()
        selectionPolicy = nil
        return failure("target_changed")
    }

    /// The picture's fields, and the window it is of once one was taken.
    private static func picture(of window: FrontWindow, pid: pid_t)
        -> ([String: Any], (number: CGWindowID, unique: Bool)?)
    {
        guard
            let frame = window.frame,
            let found = WindowPicture.match(pid: pid, frame: frame)
        else { return (["no_image": "no_window"], nil) }
        guard CGPreflightScreenCaptureAccess() else {
            return (["no_image": "screen_recording_denied"], nil)
        }
        guard let jpeg = WindowPicture.take(found.number) else {
            let denied = System.screenRecordingNow() == false
            return (["no_image": denied ? "screen_recording_denied" : "capture_failed"], nil)
        }
        var reply: [String: Any] = [
            "image": ["media_type": "image/jpeg", "data": jpeg.base64EncodedString()],
            "bounds": wireBounds(frame),
        ]
        // Another window of the app at the same place still leaves a picture to answer from, but no
        // window a spoken control could name.
        if found.unique { reply["window_id"] = Int(found.number) }
        return (reply, found)
    }
}
