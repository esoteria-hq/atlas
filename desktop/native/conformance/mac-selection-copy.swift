// Production selection copying against a named pasteboard: no real app reads or keyboard input.
import AppKit
import ApplicationServices
import Carbon

enum Accessibility {
    static func application(_ pid: pid_t) -> AXUIElement { AXUIElementCreateApplication(pid) }
    static func element(_ element: AXUIElement, _ attribute: String) -> AXUIElement? { nil }
    static func string(_ element: AXUIElement, _ attribute: String) -> String? { nil }
}
enum System {
    static let secureInputEnabled = false
}
enum Typing {
    static func pressCommand(typing: String, fallback: CGKeyCode) {
        fatalError("Selection checks must inject their copy action, never send keyboard input")
    }
}

@main
enum SelectionCopyTests {
    static func expect(_ condition: Bool, _ message: String) {
        guard condition else {
            fputs("\(message)\n", stderr)
            exit(1)
        }
    }

    static func main() {
        let pasteboard = NSPasteboard.withUniqueName()
        defer { pasteboard.releaseGlobally() }
        pasteboard.setString("Original clipboard", forType: .string)
        let selected = Selection.copyRoundTrip(pasteboard: pasteboard) {
            pasteboard.clearContents()
            pasteboard.setString("Browser highlight", forType: .string)
        }
        expect(selected == "Browser highlight", "Copy must return the browser highlight")
        expect(
            pasteboard.string(forType: .string) == "Original clipboard",
            "A completed capture must restore the original pasteboard"
        )

        let empty = Selection.copyRoundTrip(pasteboard: pasteboard, copy: {})
        expect(empty == nil, "No selection must not return the old clipboard as context")
        pasteboard.clearContents()
        pasteboard.setString("The user's later copy", forType: .string)
        RunLoop.current.run(until: Date().addingTimeInterval(1.2))
        expect(
            pasteboard.string(forType: .string) == "The user's later copy",
            "A timed-out capture must not overwrite what the user copies afterward"
        )
        print("Selection copying preserves a later user copy after a timeout")
    }
}
