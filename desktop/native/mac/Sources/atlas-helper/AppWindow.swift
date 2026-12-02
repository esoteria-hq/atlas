// The app and window an app-* command drives, and the 1280×800 canvas its coordinates are in.
import AppKit
import ApplicationServices

/// A refusal carried out of a helper step as its contract error code.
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
        else { throw Refusal("no_window") }
        return window
    }
}

/// The running app a request's `pid` names, checked in the contract's order: running, then
/// Accessibility granted.
enum AppTarget {
    static func app(_ pid: pid_t, expectedBundleId: String? = nil) throws -> NSRunningApplication {
        guard let app = NSRunningApplication(processIdentifier: pid), !app.isTerminated else {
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
