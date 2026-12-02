// The rep's highlighted text: Accessibility first, then in a browser a ⌘C round trip that puts the whole pasteboard back.
import AppKit
import ApplicationServices
import Carbon

enum Selection {
    static let maxCharacters = 8000
    /// A browser answers ⌘C in a few ms; past this nobody is going to write the pasteboard.
    private static let copyWait: TimeInterval = 0.4

    /// `copyIfEmpty` allows the ⌘C: only in a supported browser, whose web content Accessibility
    /// doesn't answer for, and never while secure input is on (old Atlas ADR-760). Posting the
    /// keystroke needs Accessibility.
    static func read(pid: pid_t, copyIfEmpty: Bool) -> String? {
        let focused = Accessibility.element(
            Accessibility.application(pid), kAXFocusedUIElementAttribute)
        let selected = focused.flatMap { Accessibility.string($0, kAXSelectedTextAttribute) }
        if let text = meaningful(selected) { return text }
        let held = CGEventSource.flagsState(.combinedSessionState)
        guard copyIfEmpty, !System.secureInputEnabled,
            NSWorkspace.shared.frontmostApplication?.processIdentifier == pid,
            held.intersection([.maskCommand, .maskAlternate, .maskControl, .maskShift]).isEmpty,
            CGPreflightPostEventAccess()
        else { return nil }
        return meaningful(copyRoundTrip())
    }

    private static func meaningful(_ text: String?) -> String? {
        guard let text, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return nil
        }
        return String(text.prefix(maxCharacters))
    }

    /// An unchanged changeCount means nothing was highlighted, so what the rep copied an hour ago
    /// is never reported as the selection.
    static func copyRoundTrip(
        pasteboard: NSPasteboard = .general,
        copy: () -> Void = { Typing.pressCommand(typing: "c", fallback: CGKeyCode(kVK_ANSI_C)) }
    ) -> String? {
        let before = pasteboard.changeCount
        let saved = snapshot(pasteboard)
        copy()
        let deadline = Date().addingTimeInterval(copyWait)
        while pasteboard.changeCount == before, Date() < deadline { usleep(10_000) }
        // After timeout, a later pasteboard change could be the user's next copy.
        guard pasteboard.changeCount != before else { return nil }
        let copied = pasteboard.string(forType: .string)
        restore(saved, to: pasteboard)
        return copied
    }

    /// Every item and every type, not only text: the rep may have an image or a file copied.
    private static func snapshot(
        _ pasteboard: NSPasteboard
    ) -> [[NSPasteboard.PasteboardType: Data]] {
        (pasteboard.pasteboardItems ?? []).map { item in
            var representations: [NSPasteboard.PasteboardType: Data] = [:]
            for type in item.types {
                if let data = item.data(forType: type) { representations[type] = data }
            }
            return representations
        }
    }

    private static func restore(
        _ saved: [[NSPasteboard.PasteboardType: Data]], to pasteboard: NSPasteboard
    ) {
        pasteboard.clearContents()
        let items = saved.map { representations in
            let item = NSPasteboardItem()
            for (type, data) in representations { item.setData(data, forType: type) }
            return item
        }
        if !items.isEmpty { pasteboard.writeObjects(items) }
    }
}
