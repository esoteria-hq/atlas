// Keeps the latest Compose capture's destination private to this helper and checks it before use.
import AppKit
import ApplicationServices
import CryptoKit

enum Target {
    private struct Snapshot {
        let token: String
        let pid: pid_t
        let window: AXUIElement
        let field: AXUIElement
        let url: String?
        let browser: Bool
        let insertion: Insertion?
    }

    private struct Insertion {
        let value: SHA256.Digest
        let range: NSRange
    }

    private static var captured: Snapshot?

    static func clear() { captured = nil }

    /// Missing Accessibility identity never grants permission to paste into an arbitrary field.
    static func remember(pid: pid_t, window: FrontWindow, url: String?, browser: Bool) -> String? {
        guard !System.secureInputEnabled,
            let pictured = window.pictured,
            let field = focused(pid),
            Accessibility.string(field, kAXSubroleAttribute) != "AXSecureTextField",
            !browser || url != nil
        else { return nil }
        let token = UUID().uuidString
        let insertion = fingerprint(field).flatMap { value in
            selectedRange(field).map { Insertion(value: value, range: $0) }
        }
        captured = Snapshot(
            token: token, pid: pid, window: pictured, field: field, url: url, browser: browser,
            insertion: insertion)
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
            (saved.browser ? window.tabURL() : nil) == saved.url,
            let current = focused(saved.pid), CFEqual(current, saved.field),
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
