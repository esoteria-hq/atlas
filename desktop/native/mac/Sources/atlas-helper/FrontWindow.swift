// The front app's window as Accessibility sees it: the one Compose pictures, its title, and a browser tab's URL.
import AppKit
import ApplicationServices
import Foundation

struct FrontWindow {
    static let maxURLCharacters = 2000

    /// The window the rep is in: the focused standard window, else the first standard one, never
    /// a minimized one (old Atlas ADR-762). Picking by index lands on Chromium's 33 pt title strip,
    /// and a minimized window still reports its last on-screen frame.
    let pictured: AXUIElement?
    let frame: CGRect?
    let title: String?
    private let named: AXUIElement?

    init(pid: pid_t) {
        let app = Accessibility.application(pid)
        let candidates =
            [Accessibility.element(app, kAXFocusedWindowAttribute)].compactMap { $0 }
            + Accessibility.elements(app, kAXWindowsAttribute)
        let standard = candidates.filter {
            Accessibility.string($0, kAXSubroleAttribute) == kAXStandardWindowSubrole
        }
        pictured = standard.first { !Accessibility.flag($0, kAXMinimizedAttribute) }
        frame = pictured.flatMap(Accessibility.frame)
        // A minimized window still names what the rep has open; only its picture is withheld.
        named = pictured ?? standard.first
        title = named
            .flatMap { Accessibility.string($0, kAXTitleAttribute) }
            .flatMap { $0.isEmpty ? nil : $0 }
    }

    /// The pictured window's frame, read on another thread and given up after `within`; nil when
    /// there is none, Accessibility is off, or the app is too slow to say.
    static func frame(pid: pid_t, within: DispatchTimeInterval) -> CGRect? {
        final class Read: @unchecked Sendable { var frame: CGRect? }
        let read = Read()
        let done = DispatchSemaphore(value: 0)
        DispatchQueue.global(qos: .userInteractive).async {
            read.frame = FrontWindow(pid: pid).frame
            done.signal()
        }
        return done.wait(timeout: .now() + within) == .success ? read.frame : nil
    }

    /// This process's first Accessibility message to an app takes 20 to 70 ms on a loaded Mac
    /// (measured 2026-11-17; later ones take a few ms, still so 30 s on), longer than `frontmost`
    /// waits for a window. So the helper sends that first one itself, off the key path: to the
    /// front app as it starts (`warm(_:within:)`), and to each app as it comes to the front.
    static func warmEachFrontApp() {
        _ = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: nil
        ) { notification in
            guard
                let app = notification.userInfo?[NSWorkspace.applicationUserInfoKey]
                    as? NSRunningApplication
            else { return }
            let pid = app.processIdentifier
            warming.async { warm(pid) }
        }
    }

    /// Warms `pid`, waiting for it at most `within`, which a hung app may take.
    static func warm(_ pid: pid_t, within: DispatchTimeInterval) {
        let done = DispatchSemaphore(value: 0)
        warming.async {
            warm(pid)
            done.signal()
        }
        _ = done.wait(timeout: .now() + within)
    }

    private static let warming = DispatchQueue(label: "atlas.helper.ax-warming", qos: .userInitiated)

    private static func warm(_ pid: pid_t) {
        _ = Accessibility.string(Accessibility.application(pid), kAXRoleAttribute)
    }

    /// The first web area's http(s) address, breadth-first under the window. A web area's own
    /// children are page content, never searched, and the walk is bounded for a huge or hung app.
    func tabURL() -> String? {
        guard let named else { return nil }
        let deadline = Date().addingTimeInterval(0.5)
        var queue = [named]
        var next = 0
        while next < queue.count, next < 2000, Date() < deadline {
            let element = queue[next]
            next += 1
            guard Accessibility.string(element, kAXRoleAttribute) == "AXWebArea" else {
                queue += Accessibility.elements(element, kAXChildrenAttribute)
                continue
            }
            if let url = Accessibility.value(element, "AXURL") as? URL,
                let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https"
            {
                return String(url.absoluteString.prefix(Self.maxURLCharacters))
            }
        }
        return nil
    }
}
