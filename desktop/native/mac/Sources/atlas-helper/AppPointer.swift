// The app-* pointer actions: scroll through Accessibility where it can, and mouse events posted to the app's process.
//
// A mouse event posted to a pid reaches the app's queue past the window server, so the real
// cursor never moves, but AppKit takes a first click on an inactive window as activation only
// and routes no posted scroll wheel to its views: `via: "events"` means sent, not confirmed.
import AppKit
import ApplicationServices

enum MouseButton: String {
    case left, right, middle

    var cg: CGMouseButton {
        switch self {
        case .left: return .left
        case .right: return .right
        case .middle: return .center
        }
    }

    var types: (down: CGEventType, drag: CGEventType, up: CGEventType) {
        switch self {
        case .left: return (.leftMouseDown, .leftMouseDragged, .leftMouseUp)
        case .right: return (.rightMouseDown, .rightMouseDragged, .rightMouseUp)
        case .middle: return (.otherMouseDown, .otherMouseDragged, .otherMouseUp)
        }
    }
}

enum ScrollDirection: String {
    case up, down, left, right

    var isVertical: Bool { self == .up || self == .down }
    var isForward: Bool { self == .down || self == .right }
}

enum AppPointer {
    /// Its own event state, so modifiers the user is holding never join a posted event.
    static let source = CGEventSource(stateID: .privateState)
    private static let dragSteps = 12
    private static let stepOfVisible = 0.1
    private static let stepsPerPage = 10
    private static let scrollAreaAncestors = 12

    static func drag(pid: pid_t, window id: Int?, from: Aim, to: Aim, button: MouseButton) throws
        -> [String: Any]
    {
        _ = try AppTarget.app(pid)
        let window = try AppWindow.resolve(pid: pid, id: id)
        let start = try place(from, element: AppInput.element(pid: pid, aim: from), in: window)
        let end = try place(to, element: AppInput.element(pid: pid, aim: to), in: window)
        let (down, dragged, up) = button.types
        post(down, at: start, button: button, clicks: 1, pid: pid, window: window)
        for step in 1...dragSteps {
            let t = CGFloat(step) / CGFloat(dragSteps)
            let point = CGPoint(x: start.x + (end.x - start.x) * t, y: start.y + (end.y - start.y) * t)
            post(dragged, at: point, button: button, clicks: 1, pid: pid, window: window)
        }
        post(up, at: end, button: button, clicks: 1, pid: pid, window: window)
        return ["ok": true, "via": "events"]
    }

    /// Hover: the app is told the pointer is there; the real cursor stays where the user left it.
    static func move(pid: pid_t, window id: Int?, aim: Aim) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        let window = try AppWindow.resolve(pid: pid, id: id)
        let point = try place(aim, element: AppInput.element(pid: pid, aim: aim), in: window)
        post(.mouseMoved, at: point, button: .left, clicks: 0, pid: pid, window: window)
        return ["ok": true, "via": "events"]
    }

    /// `amount` steps in `direction` in the scroll area under the aim: its scroll bar moved
    /// through Accessibility, else its page actions, else a posted scroll wheel.
    static func scroll(
        pid: pid_t, window id: Int?, aim: Aim, direction: ScrollDirection, amount: Int,
        frontOnly: Bool = false
    ) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        if frontOnly {
            guard let id, case .element(let snapshot, let index) = aim, direction.isVertical,
                amount == 1 || amount == 3
            else { throw Refusal("bad_request") }
            let checked = try AppSnapshots.scrollTarget(
                pid: pid, window: id, snapshot: snapshot, id: index)
            // One Accessibility write only. An uncertain write must never turn into another
            // page action or a posted wheel event.
            guard let change = barDestination(
                area: checked.area, bar: checked.bar, direction: direction, amount: amount),
                change.next != change.current
            else { throw Refusal("not_confirmed") }
            try checked.window.requireFront(pid)
            try AppSnapshots.consumeScroll(pid: pid, snapshot: snapshot)
            guard AXUIElementSetAttributeValue(
                checked.bar, kAXValueAttribute as CFString, change.next as CFTypeRef) == .success
            else { throw Refusal("not_confirmed") }
            return ["ok": true, "via": "ax"]
        }
        let window = try AppWindow.resolve(pid: pid, id: id)
        let target = try AppInput.element(pid: pid, aim: aim)
        let point = try place(aim, element: target, in: window)
        if let area = scrollArea(around: target ?? AppInput.hit(pid: pid, at: point)),
            moveBar(of: area, direction: direction, amount: amount)
                || page(area, direction: direction, amount: amount)
        {
            return ["ok": true, "via": "ax"]
        }
        let lines = Int32(amount * 3)
        let vertical = direction.isVertical ? (direction.isForward ? -lines : lines) : 0
        let horizontal = direction.isVertical ? 0 : (direction.isForward ? -lines : lines)
        guard
            let event = CGEvent(
                scrollWheelEvent2Source: source, units: .line, wheelCount: 2,
                wheel1: vertical, wheel2: horizontal, wheel3: 0)
        else { throw Refusal("input_failed") }
        event.location = point
        stamp(event, window: window)
        event.postToPid(pid)
        return ["ok": true, "via": "events"]
    }

    static func click(
        at point: CGPoint, button: MouseButton, clicks: Int, pid: pid_t, window: AppWindow
    ) {
        let (down, _, up) = button.types
        for click in 1...clicks {
            post(down, at: point, button: button, clicks: click, pid: pid, window: window)
            post(up, at: point, button: button, clicks: click, pid: pid, window: window)
        }
    }

    /// The global point an aim lands on: the canvas pixel, or the element's centre.
    static func place(_ aim: Aim, element: AXUIElement?, in window: AppWindow) throws -> CGPoint {
        if case .point(let x, let y) = aim {
            guard let point = window.point(x: x, y: y) else { throw Refusal("outside_window") }
            return point
        }
        guard let frame = element.flatMap(Accessibility.frame) else {
            throw Refusal("element_offscreen")
        }
        let centre = CGPoint(x: frame.midX, y: frame.midY)
        guard window.frame.contains(centre) else { throw Refusal("element_offscreen") }
        return centre
    }

    private static func scrollArea(around element: AXUIElement?) -> AXUIElement? {
        var current = element
        for _ in 0...scrollAreaAncestors {
            guard let element = current else { return nil }
            if Accessibility.string(element, kAXRoleAttribute) == kAXScrollAreaRole { return element }
            current = Accessibility.element(element, kAXParentAttribute)
        }
        return nil
    }

    private static func moveBar(of area: AXUIElement, direction: ScrollDirection, amount: Int)
        -> Bool
    {
        let barAttribute =
            direction.isVertical ? kAXVerticalScrollBarAttribute : kAXHorizontalScrollBarAttribute
        guard let bar = Accessibility.element(area, barAttribute),
            let change = barDestination(area: area, bar: bar, direction: direction, amount: amount)
        else { return false }
        if change.current == change.next { return true }
        return AXUIElementSetAttributeValue(bar, kAXValueAttribute as CFString, change.next as CFTypeRef)
            == .success
    }

    private static func barDestination(
        area: AXUIElement, bar: AXUIElement, direction: ScrollDirection, amount: Int
    ) -> (current: Double, next: Double)? {
        guard
            AppState.settable(bar, kAXValueAttribute),
            let value = (Accessibility.value(bar, kAXValueAttribute) as? NSNumber)?.doubleValue,
            let visible = Accessibility.frame(area),
            let content = Accessibility.elements(area, kAXContentsAttribute).first.flatMap(
                Accessibility.frame)
        else { return nil }
        guard value.isFinite, (0...1).contains(value) else { return nil }
        let hidden =
            direction.isVertical ? content.height - visible.height : content.width - visible.width
        guard hidden > 0 else { return (value, value) }
        let shown = direction.isVertical ? visible.height : visible.width
        let step = Double(shown) * stepOfVisible * Double(amount) / Double(hidden)
        return (value, min(1, max(0, value + (direction.isForward ? step : -step))))
    }

    private static func page(_ area: AXUIElement, direction: ScrollDirection, amount: Int) -> Bool {
        let action = "AXScroll\(direction.rawValue.capitalized)ByPage"
        guard AppInput.actions(area).contains(action) else { return false }
        let pages = (amount + stepsPerPage - 1) / stepsPerPage
        for _ in 0..<pages {
            guard AXUIElementPerformAction(area, action as CFString) == .success else { return false }
        }
        return true
    }

    private static func post(
        _ type: CGEventType, at point: CGPoint, button: MouseButton, clicks: Int, pid: pid_t,
        window: AppWindow
    ) {
        guard
            let event = CGEvent(
                mouseEventSource: source, mouseType: type, mouseCursorPosition: point,
                mouseButton: button.cg)
        else { return }
        event.setIntegerValueField(.mouseEventClickState, value: Int64(clicks))
        stamp(event, window: window)
        event.postToPid(pid)
    }

    // The window server fills in the window under the pointer only for a real event.
    private static func stamp(_ event: CGEvent, window: AppWindow) {
        event.setIntegerValueField(.mouseEventWindowUnderMousePointer, value: Int64(window.number))
        event.setIntegerValueField(
            .mouseEventWindowUnderMousePointerThatCanHandleThisEvent, value: Int64(window.number))
    }
}
