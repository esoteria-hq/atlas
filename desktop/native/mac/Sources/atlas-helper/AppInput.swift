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
    // Only true text-entry roles may be "clicked" by setting AXFocused; container AXGroups (such as
    // a CEF/Electron window wrapper) report AXFocused as settable and would swallow coordinate clicks.
    private static let focusableTextRoles: Set<String> = [
        kAXTextFieldRole, kAXTextAreaRole, "AXSearchField", kAXComboBoxRole,
    ]
    // A button's label or icon is its own element, so a click looks a few ancestors up for one to press.
    private static let pressableAncestors = 3
    private static var clickSelected: [pid_t: AXUIElement] = [:]

    /// A single left or right click an element answers is an Accessibility action (`via`
    /// `ax_press`, `ax_focus`, `ax_menu`); anything else is posted mouse events (`events`), which
    /// a background window may ignore. A point is hit-tested for the app's element there.
    static func click(
        pid: pid_t, window id: Int?, aim: Aim, button: MouseButton, clicks: Int,
        frontOnly: Bool = false
    )
        throws -> [String: Any]
    {
        _ = try AppTarget.app(pid)
        let target: AXUIElement?
        let window: AppWindow
        let strict: Bool
        switch aim {
        case .element(let snapshot, let elementID):
            let checked = try AppSnapshots.pressTarget(
                pid: pid, window: id, snapshot: snapshot, id: elementID, strict: frontOnly)
            target = checked.element
            window = checked.window
            // A chat's click on a row, a label or a cell may press a parent or post the mouse.
            strict = frontOnly
            if strict { try refuseSecure(checked.element) }
        case .point:
            window = try AppWindow.resolve(pid: pid, id: id)
            let point = try AppPointer.place(aim, element: nil, in: window)
            target = hit(pid: pid, at: point)
            strict = false
        }
        if frontOnly {
            guard strict, id != nil, clicks == 1, button == .left else { throw Refusal("bad_request") }
            try window.requireFront(pid)
        }
        if clicks == 1, let target,
            let (clicked, via) = try accessibilityClick(target, button: button, strict: strict)
        {
            clickSelected[pid] = clicked
            return ["ok": true, "via": via]
        }
        // The caller named an exact AX control. A failed press must never become a mouse event.
        if strict { throw Refusal("not_confirmed") }
        if case .element(let snapshot, let elementID) = aim {
            // An unsuccessful AX call may itself have changed the window before fallback.
            _ = try AppSnapshots.pressTarget(pid: pid, window: nil, snapshot: snapshot, id: elementID)
        }
        let point = try AppPointer.place(aim, element: target, in: window)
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
        if reply["ok"] as? Bool == true {
            return ["ok": true, "via": "ax"]
        }
        // Electron/CEF combo and search fields (e.g. Spotify) often ignore kAXSelectedTextAttribute
        // while accepting kAXValueAttribute; fall back when the field is settable.
        if AppState.settable(field, kAXValueAttribute),
            let fallback = fallbackSetValue(field, appending: text)
        {
            return fallback
        }
        return reply
    }

    private static func fallbackSetValue(_ field: AXUIElement, appending text: String) -> [String: Any]? {
        let current = Accessibility.string(field, kAXValueAttribute) ?? ""
        let placeholder = Accessibility.string(field, kAXPlaceholderValueAttribute) ?? ""
        let next = (current.isEmpty || current == placeholder) ? text : (current + text)
        guard
            AXUIElementSetAttributeValue(field, kAXValueAttribute as CFString, next as CFTypeRef)
                == .success
        else { return nil }
        let deadline = Date().addingTimeInterval(readbackTimeout)
        while true {
            if let now = Accessibility.value(field, kAXValueAttribute) as? String, now.contains(text) {
                return ["ok": true, "via": "ax"]
            }
            if Date() >= deadline { return nil }
            Thread.sleep(forTimeInterval: readbackPoll)
        }
    }

    private static let readbackTimeout: TimeInterval = 0.2
    private static let readbackPoll: TimeInterval = 0.025

    /// Sets the element's value and reads it back, polling briefly for async React/CEF fields.
    static func setValue(pid: pid_t, aim: Aim, value: Any) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        guard let element = try element(pid: pid, aim: aim) else { throw Refusal("bad_request") }
        try refuseSecure(element)
        guard
            AppState.settable(element, kAXValueAttribute),
            AXUIElementSetAttributeValue(element, kAXValueAttribute as CFString, value as CFTypeRef)
                == .success
        else { throw Refusal("not_settable") }
        let deadline = Date().addingTimeInterval(readbackTimeout)
        while true {
            let now = Accessibility.value(element, kAXValueAttribute)
            let confirmed: Bool
            if let text = value as? String {
                confirmed = (now as? String) == text
            } else {
                confirmed = (now as? NSNumber)?.doubleValue == (value as? NSNumber)?.doubleValue
            }
            if confirmed { return ["ok": true, "via": "ax"] }
            if Date() >= deadline { throw Refusal("not_confirmed") }
            Thread.sleep(forTimeInterval: readbackPoll)
        }
    }

    /// One of the actions `app-state` listed for the element, such as `AXPress` or `AXIncrement`.
    static func action(pid: pid_t, window: Int?, aim: Aim, action: String) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        guard case .element(let snapshot, let id) = aim else { throw Refusal("bad_request") }
        let element: AXUIElement
        if action == kAXPressAction {
            element = try AppSnapshots.pressTarget(
                pid: pid, window: window, snapshot: snapshot, id: id).element
        } else {
            element = try AppSnapshots.element(pid: pid, snapshot: snapshot, id: id)
        }
        guard actions(element).contains(action) else { throw Refusal("action_unsupported") }
        guard AXUIElementPerformAction(element, action as CFString) == .success else {
            throw Refusal("action_failed")
        }
        if action == kAXPressAction { clickSelected[pid] = element }
        return ["ok": true, "via": "ax"]
    }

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

    /// Whether `element` took `action`. An app too slow to answer, or one the press opened a dialog
    /// in, may have taken it and still fail: that is `press_unconfirmed`, never a second press by mouse.
    private static func took(_ action: String, on element: AXUIElement) throws -> Bool {
        switch AXUIElementPerformAction(element, action as CFString) {
        case .success: return true
        case .actionUnsupported, .notImplemented, .invalidUIElement: return false
        default: throw Refusal("press_unconfirmed")
        }
    }

    private static func accessibilityClick(_ element: AXUIElement, button: MouseButton, strict: Bool)
        throws -> (AXUIElement, String)?
    {
        switch button {
        case .left:
            let editable = AppState.settable(element, kAXValueAttribute)
            let pressable = (strict || editable ? [element] : lineage(element)).first {
                actions($0).contains(kAXPressAction)
            }
            if let pressable, try took(kAXPressAction, on: pressable) {
                return (pressable, "ax_press")
            }
            let role = Accessibility.string(element, kAXRoleAttribute) ?? ""
            if focusableTextRoles.contains(role),
                AppState.settable(element, kAXFocusedAttribute),
                AXUIElementSetAttributeValue(
                    element, kAXFocusedAttribute as CFString, kCFBooleanTrue) == .success
            {
                return (element, "ax_focus")
            }
            return nil
        case .right:
            guard actions(element).contains(kAXShowMenuAction),
                try took(kAXShowMenuAction, on: element)
            else { return nil }
            return (element, "ax_menu")
        case .middle:
            return nil
        }
    }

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
