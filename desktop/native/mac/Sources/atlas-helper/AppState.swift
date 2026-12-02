// `app-state`: one window's accessibility tree, bounded, with element ids later app-* commands act on.
import AppKit
import ApplicationServices

enum AppState {
    static let maxElements = 400
    private static let maxVisited = 3000
    private static let maxDepth = 40
    private static let maxText = 200
    private static let walkTime: TimeInterval = 2.0
    /// Roles drawn only to group others: left out unless they carry text or an action.
    private static let layout: Set<String> = [
        "AXGroup", "AXUnknown", "AXSplitGroup", "AXLayoutArea", "AXLayoutItem", "AXScrollArea",
    ]
    /// Actions nearly every element has, which don't make an element worth listing.
    private static let ambient: Set<String> = ["AXScrollToVisible", "AXShowMenu", "AXShowDefaultUI", "AXShowAlternateUI"]
    private static let attributes = [
        kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute,
        kAXValueAttribute, kAXPlaceholderValueAttribute, kAXEnabledAttribute,
        kAXFocusedAttribute, kAXSelectedAttribute, kAXPositionAttribute, kAXSizeAttribute,
        kAXChildrenAttribute,
    ] as [String]

    /// The reply: the app, the window and the canvas scale, every window on screen, a new
    /// `snapshot` and its `elements` in reading order (a parent before its children).
    static func read(pid: pid_t, window id: Int?, menus: Bool) throws -> [String: Any] {
        let app = try AppTarget.app(pid)
        let appElement = Accessibility.application(pid)
        // Electron builds its tree only when asked; Chromium and Cocoa ignore the attribute.
        AXUIElementSetAttributeValue(appElement, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        let window = try AppWindow.resolve(pid: pid, id: id)
        let roots = [window.element] + (menus ? [Accessibility.element(appElement, kAXMenuBarAttribute)].compactMap { $0 } : [])
        var walk = Walk(window: window, deadline: Date().addingTimeInterval(walkTime))
        for root in roots { walk.visit(root, parent: nil, depth: 0) }
        let snapshot = AppSnapshots.save(pid: pid, elements: walk.handles)
        var reply: [String: Any] = [
            "ok": true, "app": AppTarget.describe(app), "window": window.described,
            "scale": window.scale, "windows": AppWindow.all(pid: pid).map(\.described),
            "snapshot": snapshot, "elements": walk.listed, "truncated": walk.truncated,
        ]
        if let focused = Accessibility.element(appElement, kAXFocusedUIElementAttribute),
            let index = walk.handles.firstIndex(where: { CFEqual($0, focused) })
        {
            reply["focused"] = index
        }
        return reply
    }

    private struct Walk {
        let window: AppWindow
        let deadline: Date
        var handles: [AXUIElement] = []
        var listed: [[String: Any]] = []
        var visited = 0
        var truncated = false

        mutating func visit(_ element: AXUIElement, parent: Int?, depth: Int) {
            guard handles.count < maxElements, visited < maxVisited, Date() < deadline else {
                truncated = true
                return
            }
            visited += 1
            let values = Accessibility.values(element, attributes)
            let actions = AppState.actions(element)
            var fields = AppState.fields(values, actions: actions, element: element, window: window)
            var childParent = parent
            if AppState.worthListing(fields, actions: actions) {
                if let parent { fields["parent"] = parent }
                fields["id"] = handles.count
                childParent = handles.count
                handles.append(element)
                listed.append(fields)
            }
            guard depth < maxDepth else { return }
            for child in (values[kAXChildrenAttribute] as? [AXUIElement]) ?? [] {
                visit(child, parent: childParent, depth: depth + 1)
            }
        }
    }

    private static func actions(_ element: AXUIElement) -> [String] {
        var names: CFArray?
        guard AXUIElementCopyActionNames(element, &names) == .success else { return [] }
        return (names as? [String]) ?? []
    }

    private static func fields(
        _ values: [String: Any], actions: [String], element: AXUIElement, window: AppWindow
    ) -> [String: Any] {
        var fields: [String: Any] = ["role": values[kAXRoleAttribute] as? String ?? "AXUnknown"]
        let subrole = values[kAXSubroleAttribute] as? String
        if let subrole { fields["subrole"] = subrole }
        for (key, attribute) in [
            ("title", kAXTitleAttribute), ("description", kAXDescriptionAttribute),
            ("placeholder", kAXPlaceholderValueAttribute),
        ] {
            if let text = values[attribute] as? String, !text.isEmpty { fields[key] = clip(text) }
        }
        // A password field's value is never read.
        if subrole != "AXSecureTextField", let value = values[kAXValueAttribute] {
            if let text = value as? String, !text.isEmpty { fields["value"] = clip(text) }
            if let number = value as? NSNumber { fields["value"] = number }
        }
        if values[kAXValueAttribute] != nil, settable(element, kAXValueAttribute) {
            fields["settable"] = true
        }
        if (values[kAXEnabledAttribute] as? Bool) == false { fields["enabled"] = false }
        if (values[kAXFocusedAttribute] as? Bool) == true { fields["focused"] = true }
        if (values[kAXSelectedAttribute] as? Bool) == true { fields["selected"] = true }
        if let frame = Accessibility.frame(of: values) { fields["frame"] = window.canvasRect(frame) }
        if !actions.isEmpty { fields["actions"] = actions }
        return fields
    }

    private static func worthListing(_ fields: [String: Any], actions: [String]) -> Bool {
        guard layout.contains(fields["role"] as? String ?? "") else { return true }
        let hasText = ["title", "description", "value"].contains { fields[$0] != nil }
        return hasText || actions.contains { !ambient.contains($0) }
    }

    static func settable(_ element: AXUIElement, _ attribute: String) -> Bool {
        var settable = DarwinBoolean(false)
        return AXUIElementIsAttributeSettable(element, attribute as CFString, &settable) == .success
            && settable.boolValue
    }

    private static func clip(_ text: String) -> String {
        text.count > maxText ? String(text.prefix(maxText)) + "…" : text
    }
}

/// Each app's latest `app-state`: the elements its ids name. A newer state for the app replaces it.
enum AppSnapshots {
    private static var latest: [pid_t: (token: String, elements: [AXUIElement])] = [:]

    static func save(pid: pid_t, elements: [AXUIElement]) -> String {
        latest = latest.filter { NSRunningApplication(processIdentifier: $0.key) != nil }
        let token = String(UUID().uuidString.prefix(8)).lowercased()
        latest[pid] = (token, elements)
        return token
    }

    /// `snapshot_expired` for a state that isn't the app's latest, `element_not_found` for an id
    /// outside it or an element the app has since removed.
    static func element(pid: pid_t, snapshot: String, id: Int) throws -> AXUIElement {
        guard let saved = latest[pid], saved.token == snapshot else {
            throw Refusal("snapshot_expired")
        }
        guard saved.elements.indices.contains(id) else { throw Refusal("element_not_found") }
        let element = saved.elements[id]
        var role: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXRoleAttribute as CFString, &role) == .success
        else { throw Refusal("element_not_found") }
        return element
    }
}
