// `watch-focus`: focus.app, focus.window and focus.title events as the user moves between apps, windows and tabs.
import AppKit
import ApplicationServices

private func focusCallback(
    _ observer: AXObserver, _ element: AXUIElement, _ notification: CFString,
    _ refcon: UnsafeMutableRawPointer?
) {
    guard let refcon else { return }
    Unmanaged<FocusWatch>.fromOpaque(refcon).takeUnretainedValue().notice(notification as String, element)
}

/// Lives on the main thread: NSWorkspace says which app came to the front, and an AXObserver on
/// that app (moved to each new front app) says when its focused window or that window's title
/// changes. Events are written only while it is on.
final class FocusWatch {
    static let shared = FocusWatch()

    /// Reads made here run on the main thread, which delivers the key tap's events: a hung app
    /// may hold them this long, not Accessibility's 6 s default.
    private static let readTimeout: Float = 0.25

    private var activation: NSObjectProtocol?
    private var observer: AXObserver?
    private var pid: pid_t = 0
    private var window: AXUIElement?
    private var lastTitle: String?

    private var refcon: UnsafeMutableRawPointer { Unmanaged.passUnretained(self).toOpaque() }

    /// On: follows the front app from now; a second `on` changes nothing. Off: stops all three events.
    func turn(_ on: Bool) -> [String: Any] {
        guard on else {
            if let activation { NSWorkspace.shared.notificationCenter.removeObserver(activation) }
            activation = nil
            detach()
            return ["ok": true]
        }
        guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
        guard activation == nil else { return ["ok": true] }
        activation = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main
        ) { [weak self] notification in
            guard
                let app = notification.userInfo?[NSWorkspace.applicationUserInfoKey]
                    as? NSRunningApplication
            else { return }
            self?.switched(to: app)
        }
        if let front = NSWorkspace.shared.frontmostApplication { follow(front.processIdentifier) }
        return ["ok": true]
    }

    private func switched(to app: NSRunningApplication) {
        var event = System.describe(app)
        event["ok"] = nil
        event["event"] = "focus.app"
        Output.line(event)
        follow(app.processIdentifier)
    }

    fileprivate func notice(_ notification: String, _ element: AXUIElement) {
        switch notification {
        case kAXFocusedWindowChangedNotification:
            watchTitle(of: element)
            emit("focus.window", title: lastTitle)
        case kAXTitleChangedNotification:
            guard window.map({ CFEqual($0, element) }) ?? false else { return }
            let title = Self.title(of: element)
            guard title != lastTitle else { return }
            lastTitle = title
            emit("focus.title", title: title)
        default:
            break
        }
    }

    private func emit(_ name: String, title: String?) {
        var event: [String: Any] = ["event": name, "pid": Int(pid)]
        if let title { event["title"] = title }
        Output.line(event)
    }

    /// Moves the observer to `pid`'s app, listening for its focused window changing and for the
    /// focused window's title.
    private func follow(_ pid: pid_t) {
        detach()
        self.pid = pid
        var created: AXObserver?
        guard AXObserverCreate(pid, focusCallback, &created) == .success, let created else { return }
        observer = created
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, Self.readTimeout)
        AXObserverAddNotification(created, app, kAXFocusedWindowChangedNotification as CFString, refcon)
        CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(created), .commonModes)
        watchTitle(of: Accessibility.element(app, kAXFocusedWindowAttribute))
    }

    private func watchTitle(of next: AXUIElement?) {
        if let observer, let window {
            AXObserverRemoveNotification(observer, window, kAXTitleChangedNotification as CFString)
        }
        window = next
        lastTitle = nil
        guard let observer, let next else { return }
        AXUIElementSetMessagingTimeout(next, Self.readTimeout)
        AXObserverAddNotification(observer, next, kAXTitleChangedNotification as CFString, refcon)
        lastTitle = Self.title(of: next)
    }

    private func detach() {
        watchTitle(of: nil)
        if let observer {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(observer), .commonModes)
        }
        observer = nil
        pid = 0
    }

    private static func title(of window: AXUIElement) -> String? {
        Accessibility.string(window, kAXTitleAttribute).flatMap { $0.isEmpty ? nil : $0 }
    }
}
