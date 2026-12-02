// `announce`: an accessibility announcement, which VoiceOver speaks while focus stays in the user's app.
import AppKit

enum Announce {
    static let priorities: [String: NSAccessibilityPriorityLevel] = [
        "low": .low, "medium": .medium, "high": .high,
    ]

    /// A process answers accessibility clients only once AppKit has launched in it: before, an
    /// observer can't register on the helper (kAXErrorCannotComplete, measured), so nothing it
    /// announces is heard. A bare executable stays activation-policy prohibited: no Dock icon and
    /// no menu bar. Done at start, so VoiceOver knows the helper before its first announcement.
    static func launch() {
        NSApplication.shared.finishLaunching()
    }

    static func post(_ text: String, priority: NSAccessibilityPriorityLevel) -> [String: Any] {
        NSAccessibility.post(
            element: NSApp as Any, notification: .announcementRequested,
            userInfo: [.announcement: text, .priority: priority.rawValue])
        return ["ok": true]
    }
}
