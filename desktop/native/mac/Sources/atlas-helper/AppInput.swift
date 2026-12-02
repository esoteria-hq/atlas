// The app-* actions on elements: click, type, set a value, perform an action, press a key, all without fronting the app.
//
// Accessibility acts on an element wherever its window is, even behind others. Keys are posted
// to the app's process, past the window server: the app's focused field takes them while it
// stays in the background (a Chromium browser fronts itself on a ⌘ shortcut). Nothing here
// reads or writes a password field.
import AppKit
import ApplicationServices

/// Where an action lands: an element of the app's latest state, or a canvas pixel.
enum Aim {
    case element(snapshot: String, id: Int)
    case point(x: Double, y: Double)
}

enum AppInput {
    private static let secureSubrole = "AXSecureTextField"
    /// How far up from the element under a point a click looks for one it can press: a button's
    /// label or icon is its own element.
    private static let pressableAncestors = 3
    /// The field each app's last click pressed or focused: where `app-type` writes without an element.
    private static var clickSelected: [pid_t: AXUIElement] = [:]

    /// A single left or right click an element answers is an Accessibility action (`via`
    /// `ax_press`, `ax_focus`, `ax_menu`); anything else is posted mouse events (`events`), which
    /// a background window may ignore. A point is hit-tested for the app's element there.
    static func click(pid: pid_t, window id: Int?, aim: Aim, button: MouseButton, clicks: Int)
        throws -> [String: Any]
    {
        _ = try AppTarget.app(pid)
        var target = try element(pid: pid, aim: aim)
        var aimed: (window: AppWindow, point: CGPoint)?
        if case .point = aim {
            let window = try AppWindow.resolve(pid: pid, id: id)
            let point = try AppPointer.place(aim, element: nil, in: window)
            aimed = (window, point)
            target = hit(pid: pid, at: point)
        }
        if clicks == 1, let target, let (clicked, via) = accessibilityClick(target, button: button) {
            clickSelected[pid] = clicked
            return ["ok": true, "via": via]
        }
        let window = try aimed?.window ?? AppWindow.resolve(pid: pid, id: id)
        let point = try aimed?.point ?? AppPointer.place(aim, element: target, in: window)
        AppPointer.click(at: point, button: button, clicks: clicks, pid: pid, window: window)
        if let target { clickSelected[pid] = target }
        return ["ok": true, "via": "events"]
    }

    static func key(pid: pid_t, combo: KeyCombo) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        for isDown in [true, false] {
            guard
                let event = CGEvent(
                    keyboardEventSource: AppPointer.source, virtualKey: combo.keycode,
                    keyDown: isDown)
            else { throw Refusal("input_failed") }
            event.flags = combo.flags
            event.postToPid(pid)
        }
        return ["ok": true, "via": "events"]
    }

    /// Inserts at the field's selection through Accessibility and reads it back: the element
    /// given, else the field the app's last click selected, else the app's focused element.
    static func type(pid: pid_t, text: String, aim: Aim?) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        let field: AXUIElement
        if let aim, let element = try element(pid: pid, aim: aim) {
            field = element
        } else if let selected = clickSelected[pid], alive(selected) {
            field = selected
        } else if let focused = Accessibility.element(
            Accessibility.application(pid), kAXFocusedUIElementAttribute)
        {
            field = focused
        } else {
            throw Refusal("no_focused_field")
        }
        try refuseSecure(field)
        let reply = Typing.insert(text, into: field)
        guard reply["ok"] as? Bool == true else { return reply }
        return ["ok": true, "via": "ax"]
    }

    /// Sets the element's value and reads it back.
    static func setValue(pid: pid_t, aim: Aim, value: Any) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        guard let element = try element(pid: pid, aim: aim) else { throw Refusal("bad_request") }
        try refuseSecure(element)
        guard
            AppState.settable(element, kAXValueAttribute),
            AXUIElementSetAttributeValue(element, kAXValueAttribute as CFString, value as CFTypeRef)
                == .success
        else { throw Refusal("not_settable") }
        let now = Accessibility.value(element, kAXValueAttribute)
        let confirmed: Bool
        if let text = value as? String {
            confirmed = (now as? String) == text
        } else {
            confirmed = (now as? NSNumber)?.doubleValue == (value as? NSNumber)?.doubleValue
        }
        guard confirmed else { throw Refusal("not_confirmed") }
        return ["ok": true, "via": "ax"]
    }

    /// One of the actions `app-state` listed for the element, such as `AXPress` or `AXIncrement`.
    static func action(pid: pid_t, aim: Aim, action: String) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        guard let element = try element(pid: pid, aim: aim) else { throw Refusal("bad_request") }
        guard actions(element).contains(action) else { throw Refusal("action_unsupported") }
        guard AXUIElementPerformAction(element, action as CFString) == .success else {
            throw Refusal("action_failed")
        }
        if action == kAXPressAction { clickSelected[pid] = element }
        return ["ok": true, "via": "ax"]
    }

    /// The element an aim names; nil for a point.
    static func element(pid: pid_t, aim: Aim) throws -> AXUIElement? {
        guard case .element(let snapshot, let id) = aim else { return nil }
        return try AppSnapshots.element(pid: pid, snapshot: snapshot, id: id)
    }

    /// The app's own element at a global point, even in a window behind others.
    static func hit(pid: pid_t, at point: CGPoint) -> AXUIElement? {
        var found: AXUIElement?
        guard
            AXUIElementCopyElementAtPosition(
                Accessibility.application(pid), Float(point.x), Float(point.y), &found) == .success,
            let found
        else { return nil }
        var owner: pid_t = 0
        AXUIElementGetPid(found, &owner)
        return owner == pid ? found : nil
    }

    static func actions(_ element: AXUIElement) -> [String] {
        var names: CFArray?
        guard AXUIElementCopyActionNames(element, &names) == .success else { return [] }
        return (names as? [String]) ?? []
    }

    /// The element clicked and how, or nil when Accessibility can't click it.
    private static func accessibilityClick(_ element: AXUIElement, button: MouseButton)
        -> (AXUIElement, String)?
    {
        switch button {
        case .left:
            // An editable field is focused, never its container pressed.
            let editable = AppState.settable(element, kAXValueAttribute)
            let pressable = (editable ? [element] : lineage(element)).first {
                actions($0).contains(kAXPressAction)
            }
            if let pressable,
                AXUIElementPerformAction(pressable, kAXPressAction as CFString) == .success
            {
                return (pressable, "ax_press")
            }
            if AppState.settable(element, kAXFocusedAttribute),
                AXUIElementSetAttributeValue(
                    element, kAXFocusedAttribute as CFString, kCFBooleanTrue) == .success
            {
                return (element, "ax_focus")
            }
            return nil
        case .right:
            guard actions(element).contains(kAXShowMenuAction),
                AXUIElementPerformAction(element, kAXShowMenuAction as CFString) == .success
            else { return nil }
            return (element, "ax_menu")
        case .middle:
            return nil
        }
    }

    /// The element and its nearest ancestors, stopping below the window.
    private static func lineage(_ element: AXUIElement) -> [AXUIElement] {
        var chain = [element]
        while chain.count <= pressableAncestors,
            let parent = Accessibility.element(chain[chain.count - 1], kAXParentAttribute),
            Accessibility.string(parent, kAXRoleAttribute) != kAXWindowRole
        {
            chain.append(parent)
        }
        return chain
    }

    private static func refuseSecure(_ element: AXUIElement) throws {
        if Accessibility.string(element, kAXSubroleAttribute) == secureSubrole {
            throw Refusal("secure_field")
        }
    }

    private static func alive(_ element: AXUIElement) -> Bool {
        var role: CFTypeRef?
        return AXUIElementCopyAttributeValue(element, kAXRoleAttribute as CFString, &role) == .success
    }
}
