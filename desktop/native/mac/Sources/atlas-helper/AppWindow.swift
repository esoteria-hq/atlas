// The app and window an app-* command drives, and the 1280×800 canvas its coordinates are in.
import AppKit
import ApplicationServices
import Darwin

struct Refusal: Error {
    let code: String
    init(_ code: String) { self.code = code }
}

/// One of the app's windows on screen. `scale` is canvas pixels per window point: the window is
/// drawn at the canvas's top-left at that scale, as large as fits in 1280×800.
struct AppWindow {
    static let canvas = CGSize(width: 1280, height: 800)

    let element: AXUIElement
    let number: CGWindowID
    let frame: CGRect
    let title: String?
    let subrole: String?

    var scale: Double {
        min(Double(Self.canvas.width / frame.width), Double(Self.canvas.height / frame.height))
    }

    /// The global point under canvas pixel (x, y), or nil past the drawn window.
    func point(x: Double, y: Double) -> CGPoint? {
        let point = CGPoint(x: frame.minX + x / scale, y: frame.minY + y / scale)
        guard x >= 0, y >= 0, point.x < frame.maxX, point.y < frame.maxY else { return nil }
        return point
    }

    /// A global rectangle in canvas pixels, rounded.
    func canvasRect(_ rect: CGRect) -> [String: Int] {
        [
            "x": Int(((rect.minX - frame.minX) * scale).rounded()),
            "y": Int(((rect.minY - frame.minY) * scale).rounded()),
            "width": Int((rect.width * scale).rounded()),
            "height": Int((rect.height * scale).rounded()),
        ]
    }

    /// `id`, `title` (when any), `subrole` (when any) and the frame in global points.
    var described: [String: Any] {
        var fields: [String: Any] = [
            "id": Int(number), "x": Double(frame.minX), "y": Double(frame.minY),
            "width": Double(frame.width), "height": Double(frame.height),
        ]
        if let title, !title.isEmpty { fields["title"] = title }
        if let subrole { fields["subrole"] = subrole }
        return fields
    }

    // A spoken control may wait on a permission card. Never bring a different app
    // or an unfocused window back to the front to finish that press.
    func requireFront(_ pid: pid_t) throws {
        guard NSWorkspace.shared.frontmostApplication?.processIdentifier == pid,
            let focused = Accessibility.element(Accessibility.application(pid), kAXFocusedWindowAttribute),
            CFEqual(element, focused),
            WindowPicture.windowNumber(pid: pid, frame: frame, requireUnique: true) == number
        else { throw Refusal("snapshot_expired") }
    }

    /// The app's windows Accessibility can see and the window server shows, the focused one first.
    /// A minimized window or one on another Space has no on-screen number and is left out.
    static func all(pid: pid_t) -> [AppWindow] {
        let app = Accessibility.application(pid)
        var seen: [AXUIElement] = []
        let candidates =
            [Accessibility.element(app, kAXFocusedWindowAttribute)].compactMap { $0 }
            + Accessibility.elements(app, kAXWindowsAttribute)
        var windows: [AppWindow] = []
        for element in candidates where !seen.contains(where: { CFEqual($0, element) }) {
            seen.append(element)
            guard
                !Accessibility.flag(element, kAXMinimizedAttribute),
                let frame = Accessibility.frame(element),
                let number = WindowPicture.windowNumber(pid: pid, frame: frame)
            else { continue }
            windows.append(
                AppWindow(
                    element: element, number: number, frame: frame,
                    title: Accessibility.string(element, kAXTitleAttribute),
                    subrole: Accessibility.string(element, kAXSubroleAttribute)))
        }
        return windows
    }

    /// The window `id` names, or else the focused standard window, else the first standard one.
    static func resolve(pid: pid_t, id: Int?) throws -> AppWindow {
        let windows = all(pid: pid)
        if let id {
            guard let window = windows.first(where: { Int($0.number) == id }) else {
                throw Refusal("window_not_found")
            }
            return window
        }
        guard
            let window = windows.first(where: { $0.subrole == kAXStandardWindowSubrole })
                ?? windows.first
        else { throw Refusal(absenceCode(pid: pid)) }
        return window
    }

    /// Bring `pid` and its window onto the current Space: unhide, unminimize, activate, and reopen
    /// its main window via Launch Services (switching Spaces if needed) until a window is visible.
    static func focus(pid: pid_t, id: Int?) throws -> [String: Any] {
        let app = try AppTarget.app(pid)
        if app.isHidden { _ = app.unhide() }
        unminimizeWindows(pid: pid)
        _ = app.activate(options: [])
        if let window = waitForWindow(pid: pid, id: id, timeout: 0.45) {
            return focusedReply(app: app, window: window)
        }
        if let url = app.bundleURL {
            reopen(url)
        }
        unminimizeWindows(pid: pid)
        if let window = waitForWindow(pid: pid, id: id, timeout: 2.0) {
            return focusedReply(app: app, window: window)
        }
        if id != nil { throw Refusal("window_not_found") }
        throw Refusal("no_window")
    }

    private static func absenceCode(pid: pid_t) -> String {
        let app = Accessibility.application(pid)
        let axWindows = Accessibility.elements(app, kAXWindowsAttribute)
        if !axWindows.isEmpty && axWindows.allSatisfy({ Accessibility.flag($0, kAXMinimizedAttribute) }) {
            return "window_minimized"
        }
        if WindowPicture.hasOffscreenWindow(pid: pid) {
            return "window_on_other_space"
        }
        return "no_window"
    }

    private static func unminimizeWindows(pid: pid_t) {
        let appElement = Accessibility.application(pid)
        for axWindow in Accessibility.elements(appElement, kAXWindowsAttribute) {
            if Accessibility.flag(axWindow, kAXMinimizedAttribute) {
                AXUIElementSetAttributeValue(axWindow, kAXMinimizedAttribute as CFString, kCFBooleanFalse)
            }
        }
    }

    private static func reopen(_ url: URL) {
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = true
        configuration.addsToRecentItems = false
        let done = DispatchSemaphore(value: 0)
        NSWorkspace.shared.openApplication(at: url, configuration: configuration) { _, _ in
            done.signal()
        }
        _ = done.wait(timeout: .now() + .seconds(2))
    }

    private static func waitForWindow(pid: pid_t, id: Int?, timeout: TimeInterval) -> AppWindow? {
        let deadline = Date().addingTimeInterval(timeout)
        while true {
            let windows = all(pid: pid)
            if let id {
                if let match = windows.first(where: { Int($0.number) == id }) { return match }
            } else if let chosen = windows.first(where: { $0.subrole == kAXStandardWindowSubrole })
                ?? windows.first
            {
                return chosen
            }
            if Date() >= deadline { return nil }
            Thread.sleep(forTimeInterval: 0.05)
        }
    }

    private static func focusedReply(app: NSRunningApplication, window: AppWindow) -> [String: Any] {
        AXUIElementPerformAction(window.element, kAXRaiseAction as CFString)
        return [
            "ok": true,
            "app": AppTarget.describe(app),
            "window": window.described,
            "windows": all(pid: app.processIdentifier).map(\.described),
        ]
    }
}

/// The running app a request's `pid` names, checked in the contract's order: running, then
/// Accessibility granted.
enum AppTarget {
    private static let lookupRetries = 3
    private static let lookupRetryDelay: useconds_t = 25_000

    /// Looks up the running application for `pid`, falling back to `NSWorkspace.shared.runningApplications`
    /// and retrying briefly if Launch Services transiently misses an alive process off the main thread.
    static func runningApp(pid: pid_t) -> NSRunningApplication? {
        if let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated {
            return app
        }
        guard processExists(pid) else { return nil }
        if let app = workspaceApp(pid: pid) {
            return app
        }
        for _ in 0..<lookupRetries {
            usleep(lookupRetryDelay)
            guard processExists(pid) else { return nil }
            if let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated {
                return app
            }
            if let app = workspaceApp(pid: pid) {
                return app
            }
        }
        return nil
    }

    private static func processExists(_ pid: pid_t) -> Bool {
        guard pid > 0 else { return false }
        return kill(pid, 0) == 0 || errno == EPERM
    }

    private static func workspaceApp(pid: pid_t) -> NSRunningApplication? {
        NSWorkspace.shared.runningApplications.first {
            $0.processIdentifier == pid && !$0.isTerminated
        }
    }

    static func app(_ pid: pid_t, expectedBundleId: String? = nil) throws -> NSRunningApplication {
        guard let app = runningApp(pid: pid) else {
            throw Refusal("app_not_running")
        }
        if let expectedBundleId, app.bundleIdentifier != expectedBundleId {
            throw Refusal("app_changed")
        }
        guard AXIsProcessTrusted() else { throw Refusal("accessibility_denied") }
        return app
    }

    /// `name`, `pid`, `bundle_id` (when known), `active` (in front) and `hidden`.
    static func describe(_ app: NSRunningApplication) -> [String: Any] {
        var fields: [String: Any] = [
            "name": app.localizedName ?? app.bundleIdentifier ?? "",
            "pid": Int(app.processIdentifier),
            "checks_bundle_id": true,
            "active": app.isActive,
            "hidden": app.isHidden,
        ]
        if let bundleId = app.bundleIdentifier { fields["bundle_id"] = bundleId }
        return fields
    }
}
