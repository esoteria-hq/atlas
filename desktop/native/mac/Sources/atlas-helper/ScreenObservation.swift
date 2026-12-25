// What was on the display when `screen-screenshot` took its picture. Input acts on that picture, so
// it goes ahead only while the same thing is still there to receive it.
import AppKit
import ApplicationServices
import CoreGraphics
import Foundation

struct ScreenObservation {
    /// The last picture taken. Requests run one at a time, and a new or failed one replaces it.
    static var latest: ScreenObservation?

    let id = UUID().uuidString
    private let atlasPid: Int?
    private let frontPid: pid_t?
    private let focused: AXUIElement?
    private let windows: [Window]

    private struct Window: Equatable {
        let number: Int
        let owner: Int
        let layer: Int
        let bounds: CGRect
    }

    init(atlasPid: Int?) {
        self.atlasPid = atlasPid
        frontPid = Self.frontApp()
        focused = Self.focusedWindow(frontPid)
        windows = Self.onScreen(except: atlasPid)
    }

    /// The picture a request acts on. An older one, or none, is out of date.
    static func named(_ fields: Fields) throws -> ScreenObservation {
        let id = try fields.string("observation_id")
        guard let latest, latest.id == id else { throw Refusal("target_changed") }
        return latest
    }

    /// Keys go to the front app's focused window, wherever the pointer is.
    var sameFront: Bool {
        guard Self.frontApp() == frontPid else { return false }
        switch (focused, Self.focusedWindow(frontPid)) {
        case (nil, nil):
            // The app doesn't say which window has the keys, so its top one stands for it.
            return Self.top(windows, of: frontPid) == Self.top(Self.onScreen(except: atlasPid), of: frontPid)
        case (let before?, let now?): return CFEqual(before, now)
        default: return false
        }
    }

    /// Spotlight, a menu or another panel takes the keys while its app isn't in front, and gives them
    /// to the window behind as it goes. Only which panels show counts: one grows as it is used.
    var samePanels: Bool {
        Self.panels(windows) == Self.panels(Self.onScreen(except: atlasPid))
    }

    func requireSameKeyTarget() throws {
        guard sameFront, samePanels else { throw Refusal("target_changed") }
    }

    func requireSameFront() throws {
        guard sameFront else { throw Refusal("target_changed") }
    }

    func requireSameFrontApp() throws {
        guard Self.frontApp() == frontPid else { throw Refusal("target_changed") }
    }

    /// A pointer event goes to what is under it, whichever app is in front: approving a card in
    /// Atlas fronts Atlas and leaves the window that was seen where it was.
    func requireSame(at points: [CGPoint]) throws {
        let now = Self.onScreen(except: atlasPid)
        guard points.allSatisfy({ Self.stack(windows, at: $0) == Self.stack(now, at: $0) })
        else { throw Refusal("target_changed") }
    }

    /// The windows holding `point`, front to back, down to the first ordinary one. System layers
    /// above it (menus, panels, the Dock) count, as one can cover the whole display unseen.
    private static func stack(_ windows: [Window], at point: CGPoint) -> [Window] {
        let holding = windows.filter { $0.bounds.contains(point) }
        guard let ordinary = holding.firstIndex(where: { $0.layer <= 0 }) else { return holding }
        return Array(holding[...ordinary])
    }

    private static func panels(_ windows: [Window]) -> Set<Int> {
        Set(windows.filter { $0.layer > 0 }.map(\.number))
    }

    private static func top(_ windows: [Window], of pid: pid_t?) -> Int? {
        windows.first { $0.layer == 0 && $0.owner == pid.map(Int.init) }?.number
    }

    private static func frontApp() -> pid_t? {
        NSWorkspace.shared.frontmostApplication?.processIdentifier
    }

    private static func focusedWindow(_ pid: pid_t?) -> AXUIElement? {
        pid.flatMap {
            Accessibility.element(Accessibility.application($0), kAXFocusedWindowAttribute)
        }
    }

    /// Atlas's own windows are left out (main keeps input off them), and so is the drawn cursor,
    /// which follows the pointer.
    private static func onScreen(except atlasPid: Int?) -> [Window] {
        let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] ?? []
        let cursor = Int(CGWindowLevelForKey(.cursorWindow))
        return list.compactMap { entry in
            guard
                let number = (entry[kCGWindowNumber as String] as? NSNumber)?.intValue,
                let owner = (entry[kCGWindowOwnerPID as String] as? NSNumber)?.intValue,
                owner != atlasPid,
                let bounds = (entry[kCGWindowBounds as String] as? NSDictionary).flatMap({
                    CGRect(dictionaryRepresentation: $0 as CFDictionary)
                })
            else { return nil }
            let layer = (entry[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
            let alpha = (entry[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1
            guard layer < cursor, alpha > 0.01 else { return nil }
            return Window(number: number, owner: owner, layer: layer, bounds: bounds)
        }
    }
}
