// Keeps the latest Compose capture's destination private to this helper and checks it before use.
import AppKit
import ApplicationServices
import CryptoKit

enum Target {
    struct Snapshot {
        let token: String
        let pid: pid_t
        let window: AXUIElement
        let context: WindowContext?
        let field: AXUIElement
        let url: String?
        let browser: Bool
        let insertion: Insertion?
        let created = Date()
        var selection: Data?
    }

    /// A chat or editor can recycle both the window and its empty field for a new destination.
    struct WindowContext: Equatable {
        private let title: Data?
        private let document: Data?
        private let page: Bool

        init?(_ window: AXUIElement, page: Bool, blocked: Blocklist? = nil) {
            self.page = page
            guard let values = Accessibility.completeValues(window, [kAXTitleAttribute, "AXDocument"])
            else { return nil }
            let label = (values[kAXTitleAttribute] as? String).map { steadyTitle($0, page: page) }
            let raw = values["AXDocument"]
            let address = (raw as? URL)?.absoluteString ?? raw as? String
            guard values[kAXTitleAttribute] == nil || label != nil,
                raw == nil || address != nil,
                blocked?.blocksHost(of: address) != true
            else { return nil }
            title = Self.digest(label)
            document = Self.digest(address)
            if title == nil && document == nil { return nil }
        }

        func matches(_ front: FrontWindow) -> Bool { title == Self.digest(front.title.map { steadyTitle($0, page: page) }) }

        private static func digest(_ value: String?) -> Data? {
            guard let value, !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            else { return nil }
            return Data(SHA256.hash(data: Data(value.utf8)))
        }
    }

    /// Require a complete path to the exact window. Only a checked browser can own a web field.
    static func belongs(_ field: AXUIElement, to window: AXUIElement, page: String?) -> Bool {
        var element = field
        var sawPage = false
        for _ in 0..<64 {
            guard let parent = Accessibility.element(element, kAXParentAttribute),
                let role = Accessibility.string(parent, kAXRoleAttribute)
            else { return false }
            if role == "AXWebArea" {
                guard !sawPage, let page, let address = Accessibility.value(parent, "AXURL") as? URL,
                    address.absoluteString == page
                else { return false }
                sawPage = true
            }
            if CFEqual(parent, window) { return role == "AXWindow" && sawPage == (page != nil) }
            element = parent
        }
        return false
    }

    struct Insertion {
        let value: SHA256.Digest
        let range: NSRange
    }

    private static var captured: Snapshot?

    private(set) static var generation = UUID()

    static func clear() {
        captured = nil
        generation = UUID()
    }

    static func noteSelection(_ token: String, _ text: String?) {
        guard captured?.token == token else { return }
        captured?.selection = text.map { Data(SHA256.hash(data: Data($0.utf8))) }
    }

    /// Hand off the original digest, never a fresh fingerprint of whatever is now focused.
    static func consume(_ token: String) -> Snapshot? {
        guard let saved = captured, saved.token == token else { return nil }
        clear()
        return (0..<WritingSession.longest).contains(-saved.created.timeIntervalSinceNow) ? saved : nil
    }

    /// Missing Accessibility identity never grants permission to paste into an arbitrary field.
    static func remember(pid: pid_t, window: FrontWindow, url: String?, browser: Bool) -> String? {
        guard !System.secureInputEnabled,
            let pictured = window.pictured,
            let field = focused(pid),
            Accessibility.string(field, kAXSubroleAttribute) != "AXSecureTextField",
            !browser || url != nil
        else { return nil }
        let token = UUID().uuidString
        let context = WindowContext(pictured, page: browser)
        if let context, !context.matches(window) { return nil }
        let insertion: Insertion?
        if context != nil, belongs(field, to: pictured, page: browser ? url : nil),
            let value = fingerprint(field), let range = selectedRange(field)
        {
            insertion = Insertion(value: value, range: range)
        } else {
            insertion = nil
        }
        captured = Snapshot(
            token: token, pid: pid, window: pictured, context: context, field: field,
            url: url, browser: browser, insertion: insertion)
        return token
    }

    /// Only a captured writable field with unchanged contents and selection permits insertion.
    static func field(for token: String) -> AXUIElement? {
        guard let saved = matching(token), let insertion = saved.insertion,
            fingerprint(saved.field) == insertion.value,
            selectedRange(saved.field) == insertion.range,
            matching(token) != nil
        else { return nil }
        return saved.field
    }

    /// Read-only context can be selected later without granting any permission to insert there.
    static func selectionPID(for token: String) -> pid_t? {
        guard let saved = matching(token), saved.insertion == nil || field(for: token) != nil
        else { return nil }
        return saved.pid
    }

    private static func matching(_ token: String) -> Snapshot? {
        guard let saved = captured, saved.token == token, !System.secureInputEnabled,
            NSWorkspace.shared.frontmostApplication?.processIdentifier == saved.pid
        else { return nil }
        let window = FrontWindow(pid: saved.pid)
        guard let currentWindow = window.pictured, CFEqual(currentWindow, saved.window),
            WindowContext(currentWindow, page: saved.browser) == saved.context, saved.context?.matches(window) != false,
            (saved.browser ? window.tabURL() : nil) == saved.url,
            let current = focused(saved.pid), CFEqual(current, saved.field),
            saved.insertion == nil || belongs(current, to: currentWindow, page: saved.url),
            NSWorkspace.shared.frontmostApplication?.processIdentifier == saved.pid,
            let checked = focused(saved.pid), CFEqual(checked, saved.field)
        else { return nil }
        return saved
    }

    private static func focused(_ pid: pid_t) -> AXUIElement? {
        Accessibility.element(Accessibility.application(pid), kAXFocusedUIElementAttribute)
    }

    private static func fingerprint(_ field: AXUIElement) -> SHA256.Digest? {
        Accessibility.string(field, kAXValueAttribute).map { SHA256.hash(data: Data($0.utf8)) }
    }

    private static func selectedRange(_ field: AXUIElement) -> NSRange? {
        guard let value = Accessibility.value(field, kAXSelectedTextRangeAttribute),
            CFGetTypeID(value) == AXValueGetTypeID()
        else { return nil }
        var range = CFRange()
        guard AXValueGetValue(value as! AXValue, .cfRange, &range) else { return nil }
        return NSRange(location: range.location, length: range.length)
    }
}
