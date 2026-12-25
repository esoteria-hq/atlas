// `app-state`: one window's accessibility tree, bounded, with element ids later app-* commands act on.
import AppKit
import ApplicationServices

enum AppState {
    static let maxElements = 400
    private static let maxVisited = 3000
    private static let maxDepth = 40
    private static let maxText = 200
    private static let walkTime: TimeInterval = 2.0
    private static let enhancedWait: TimeInterval = 0.25
    private static let enhancedPoll: TimeInterval = 0.025
    private static let chromeSubroles: Set<String> = [
        "AXCloseButton", "AXMinimizeButton", "AXFullScreenButton", "AXZoomButton",
    ]
    private static let layout: Set<String> = [
        "AXGroup", "AXUnknown", "AXSplitGroup", "AXLayoutArea", "AXLayoutItem", "AXScrollArea",
        "AXCell", "AXColumn", "AXList",
    ]
    private static let ambient: Set<String> = ["AXScrollToVisible", "AXShowMenu", "AXShowDefaultUI", "AXShowAlternateUI"]
    private static let attributes = [
        kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute,
        kAXValueAttribute, kAXPlaceholderValueAttribute, kAXEnabledAttribute,
        kAXFocusedAttribute, kAXSelectedAttribute, kAXPositionAttribute, kAXSizeAttribute,
        kAXChildrenAttribute,
    ] as [String]

    /// The reply: the app, the window and the canvas scale, every window on screen, a new
    /// `snapshot` and its `elements` in reading order (a parent before its children).
    static func read(pid: pid_t, window id: Int?, menus: Bool, frontOnly: Bool = false)
        throws -> [String: Any]
    {
        let app = try AppTarget.app(pid)
        let appElement = Accessibility.application(pid)
        // Electron builds its tree only when asked; Chromium and Cocoa ignore the attribute.
        AXUIElementSetAttributeValue(appElement, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        let window = try AppWindow.resolve(pid: pid, id: id)
        if frontOnly { try window.requireFront(pid) }
        var walk = walkWindow(window)
        if isHollowTree(walk.listed) {
            // CEF/Chromium apps (e.g. Spotify) ignore AXManualAccessibility and only populate
            // their DOM accessibility tree once AXEnhancedUserInterface is enabled.
            AXUIElementSetAttributeValue(
                appElement, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
            let retryDeadline = Date().addingTimeInterval(enhancedWait)
            while Date() < retryDeadline {
                Thread.sleep(forTimeInterval: enhancedPoll)
                let retried = walkWindow(window)
                if !isHollowTree(retried.listed) {
                    walk = retried
                    break
                }
            }
        }
        if menus, let menuBar = Accessibility.element(appElement, kAXMenuBarAttribute) {
            walk.visit(menuBar, parent: nil, depth: 0, inMenu: true)
        }
        if frontOnly { try window.requireFront(pid) }
        let snapshot = AppSnapshots.save(pid: pid, window: window, elements: walk.handles)
        var reply: [String: Any] = [
            "ok": true, "app": AppTarget.describe(app), "window": window.described,
            "scale": window.scale, "windows": AppWindow.all(pid: pid).map(\.described),
            "snapshot": snapshot, "elements": walk.listed, "truncated": walk.truncated,
        ]
        if frontOnly { reply["front_scroll_supported"] = true }
        if let focused = Accessibility.element(appElement, kAXFocusedUIElementAttribute),
            let index = walk.handles.firstIndex(where: { CFEqual($0.element, focused) })
        {
            reply["focused"] = index
        }
        return reply
    }

    private static func walkWindow(_ window: AppWindow) -> Walk {
        var walk = Walk(window: window, deadline: Date().addingTimeInterval(walkTime))
        walk.visit(window.element, parent: nil, depth: 0, inMenu: false)
        return walk
    }

    private static func isHollowTree(_ elements: [[String: Any]]) -> Bool {
        !elements.contains { element in
            let role = element["role"] as? String ?? "AXUnknown"
            let subrole = element["subrole"] as? String ?? ""
            if role == kAXWindowRole || layout.contains(role) || chromeSubroles.contains(subrole) {
                return false
            }
            return true
        }
    }

    private struct Walk {
        let window: AppWindow
        let deadline: Date
        var handles: [ObservedElement] = []
        var listed: [[String: Any]] = []
        var visited = 0
        var truncated = false

        mutating func visit(_ element: AXUIElement, parent: Int?, depth: Int, inMenu: Bool) {
            guard handles.count < maxElements, visited < maxVisited, Date() < deadline else {
                truncated = true
                return
            }
            visited += 1
            let values = Accessibility.values(element, attributes)
            let frame = Accessibility.frame(of: values)
            let role = values[kAXRoleAttribute] as? String ?? "AXUnknown"
            let offscreen =
                !inMenu
                && frame.map {
                    $0.width <= 0 || $0.height <= 0 || !$0.intersects(window.frame)
                } == true
            if offscreen, let frame, frame.width > 0, frame.height > 0,
                role == kAXRowRole || role == kAXCellRole
            {
                return
            }
            let actions = AppState.actions(element)
            var fields = AppState.fields(
                values, actions: actions, element: element, frame: frame, window: window)
            let parentTitle = parent.flatMap { listed[$0]["title"] as? String }
            let duplicateLabel =
                role == kAXStaticTextRole
                && fields["actions"] == nil
                && fields["settable"] == nil
                && parentTitle != nil
                && (fields["value"] as? String) == parentTitle
            var childParent = parent
            if !offscreen && !duplicateLabel && AppState.worthListing(fields, actions: actions) {
                if let parent { fields["parent"] = parent }
                fields["id"] = handles.count
                childParent = handles.count
                handles.append(ObservedElement(element, values: values))
                listed.append(fields)
            }
            guard depth < maxDepth else { return }
            for child in (values[kAXChildrenAttribute] as? [AXUIElement]) ?? [] {
                visit(child, parent: childParent, depth: depth + 1, inMenu: inMenu)
            }
        }
    }

    private static func actions(_ element: AXUIElement) -> [String] {
        var names: CFArray?
        guard AXUIElementCopyActionNames(element, &names) == .success else { return [] }
        return (names as? [String]) ?? []
    }

    private static func fields(
        _ values: [String: Any], actions: [String], element: AXUIElement, frame: CGRect?,
        window: AppWindow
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
        if let title = fields["title"] as? String,
            let description = fields["description"] as? String, description == title
        {
            fields.removeValue(forKey: "description")
        }
        // A password field's value is never read.
        if subrole != "AXSecureTextField", let value = values[kAXValueAttribute] {
            if let text = value as? String, !text.isEmpty { fields["value"] = clip(text) }
            if let number = value as? NSNumber {
                if CFGetTypeID(number) == CFBooleanGetTypeID() {
                    // The desktop accepts numeric AX values, including checkbox and switch state.
                    fields["value"] = number.intValue
                } else {
                    fields["value"] = number
                }
            }
        }
        if values[kAXValueAttribute] != nil, settable(element, kAXValueAttribute) {
            fields["settable"] = true
        }
        if let enabled = values[kAXEnabledAttribute] as? Bool { fields["enabled"] = enabled }
        if (values[kAXFocusedAttribute] as? Bool) == true { fields["focused"] = true }
        if (values[kAXSelectedAttribute] as? Bool) == true { fields["selected"] = true }
        if let frame { fields["frame"] = window.canvasRect(frame) }
        let meaningful = actions.filter { !ambient.contains($0) }
        if !meaningful.isEmpty { fields["actions"] = meaningful }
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
    private struct Snapshot {
        let token: String
        let window: AppWindow
        let elements: [ObservedElement]
    }

    private static var latest: [pid_t: Snapshot] = [:]

    static func save(pid: pid_t, window: AppWindow, elements: [ObservedElement]) -> String {
        latest = latest.filter { NSRunningApplication(processIdentifier: $0.key) != nil }
        let token = String(UUID().uuidString.prefix(8)).lowercased()
        latest[pid] = Snapshot(token: token, window: window, elements: elements)
        return token
    }

    /// `snapshot_expired` for a state that isn't the app's latest, `element_not_found` for an id
    /// outside it or an element the app has since removed.
    static func element(pid: pid_t, snapshot: String, id: Int) throws -> AXUIElement {
        let saved = try checked(pid: pid, snapshot: snapshot, id: id)
        return saved.elements[id].element
    }

    /// An AX press must still address the actual window and control that were observed.
    /// `strict`: a spoken control, which must also be enabled, visible and in that very window.
    static func pressTarget(
        pid: pid_t, window: Int?, snapshot: String, id: Int, strict: Bool = false
    ) throws
        -> (element: AXUIElement, window: AppWindow)
    {
        let saved = try checked(pid: pid, snapshot: snapshot, id: id)
        if let window, window != Int(saved.window.number) { throw Refusal("window_not_found") }
        guard Accessibility.string(saved.window.element, kAXTitleAttribute) == saved.window.title,
            Accessibility.string(saved.window.element, kAXSubroleAttribute) == saved.window.subrole
        else { throw Refusal("snapshot_expired") }
        let observed = saved.elements[id]
        try observed.validatePress(in: saved.window, strict: strict)
        return (observed.element, saved.window)
    }

    /// A voice scroll must still have the very same window, scroll area and vertical bar.
    /// Cocoa scroll areas can omit AXEnabled. The bar itself must be enabled and unchanged.
    static func scrollTarget(pid: pid_t, window: Int, snapshot: String, id: Int) throws
        -> (area: AXUIElement, bar: AXUIElement, window: AppWindow)
    {
        let saved = try checked(pid: pid, snapshot: snapshot, id: id)
        let observed = saved.elements[id]
        let area = observed.element
        guard window == Int(saved.window.number),
            Accessibility.string(area, kAXRoleAttribute) == kAXScrollAreaRole,
            let owner = Accessibility.element(area, kAXWindowAttribute),
            CFEqual(owner, saved.window.element),
            (Accessibility.value(area, kAXEnabledAttribute) as? Bool) != false,
            let bar = Accessibility.element(area, kAXVerticalScrollBarAttribute),
            let index = saved.elements.firstIndex(where: { CFEqual($0.element, bar) })
        else { throw Refusal("snapshot_expired") }
        try observed.validatePress(in: saved.window, strict: false)
        let target = try pressTarget(
            pid: pid, window: window, snapshot: snapshot, id: index, strict: true)
        return (area, target.element, target.window)
    }

    /// Requests are serialized. Retire the observation before any scroll write, even one
    /// for which the result may never reach the caller.
    static func consumeScroll(pid: pid_t, snapshot: String) throws {
        guard latest[pid]?.token == snapshot else { throw Refusal("snapshot_expired") }
        latest.removeValue(forKey: pid)
    }

    private static func checked(pid: pid_t, snapshot: String, id: Int) throws -> Snapshot {
        guard let saved = latest[pid], saved.token == snapshot else {
            throw Refusal("snapshot_expired")
        }
        guard saved.elements.indices.contains(id) else { throw Refusal("element_not_found") }
        let window = saved.window
        // The action goes to the element itself, so another window at the same frame is no doubt
        // here. A spoken control, which must own its window, asks `requireFront` as well.
        guard let frame = Accessibility.frame(window.element), frame == window.frame,
            WindowPicture.windowNumber(pid: pid, frame: frame) == window.number
        else { throw Refusal("snapshot_expired") }
        let element = saved.elements[id].element
        var role: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXRoleAttribute as CFString, &role) == .success
        else { throw Refusal("element_not_found") }
        return saved
    }
}
