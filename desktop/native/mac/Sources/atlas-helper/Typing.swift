// Types into the focused app: an Accessibility insert with read-back, or a synthesized ⌘ shortcut (⌘V, Compose's ⌘C).
import ApplicationServices
import Carbon
import Foundation

enum Typing {
    /// Sets the focused field's selected text, then reads the field back: a Chromium or React
    /// field can accept the set and drop it (old Atlas ADR-909). Failure codes tell main what
    /// to do next: `no_focused_field`, or `not_insertable` / `not_confirmed` (paste instead).
    static func insert(_ text: String, target: String? = nil) -> [String: Any] {
        if let target {
            guard let field = Target.field(for: target) else { return failure("target_changed") }
            return insert(text, into: field)
        }
        guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
        let systemWide = AXUIElementCreateSystemWide()
        // A hung app would otherwise hold every AX call for the 6 s default.
        AXUIElementSetMessagingTimeout(systemWide, 1.0)
        var focusedRef: CFTypeRef?
        guard
            AXUIElementCopyAttributeValue(
                systemWide, kAXFocusedUIElementAttribute as CFString, &focusedRef) == .success,
            let focusedRef, CFGetTypeID(focusedRef) == AXUIElementGetTypeID()
        else { return failure("no_focused_field") }
        let focused = focusedRef as! AXUIElement  // the type id was checked above
        return insert(text, into: focused)
    }

    static func insert(_ text: String, into focused: AXUIElement) -> [String: Any] {
        AXUIElementSetMessagingTimeout(focused, 1.0)
        var settable = DarwinBoolean(false)
        guard
            AXUIElementIsAttributeSettable(
                focused, kAXSelectedTextAttribute as CFString, &settable) == .success,
            settable.boolValue,
            AXUIElementSetAttributeValue(
                focused, kAXSelectedTextAttribute as CFString, text as CFTypeRef) == .success
        else { return failure("not_insertable") }
        var valueRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(focused, kAXValueAttribute as CFString, &valueRef)
            == .success, let value = valueRef as? String, !value.contains(text)
        {
            return failure("not_confirmed")
        }
        return ["ok": true]
    }

    /// Posts ⌘V into the front app.
    static func paste(target: String? = nil) -> [String: Any] {
        if let target, Target.field(for: target) == nil { return failure("target_changed") }
        guard CGPreflightPostEventAccess() else { return failure("accessibility_denied") }
        pressCommand(typing: "v", fallback: CGKeyCode(kVK_ANSI_V))
        return ["ok": true]
    }

    /// Posts ⌘ with the key that types `character` in the rep's ASCII-capable layout, so Dvorak
    /// and AZERTY work too. Needs the post-event grant (Accessibility); the caller checks it.
    static func pressCommand(typing character: String, fallback: CGKeyCode) {
        let key = keyCode(typing: character) ?? fallback
        let source = CGEventSource(stateID: .hidSystemState)
        for isDown in [true, false] {
            let event = CGEvent(keyboardEventSource: source, virtualKey: key, keyDown: isDown)
            event?.flags = .maskCommand
            event?.post(tap: .cghidEventTap)
        }
    }

    static func keyCode(typing character: String) -> CGKeyCode? {
        guard
            let source = TISCopyCurrentASCIICapableKeyboardLayoutInputSource()?
                .takeRetainedValue(),
            let property = TISGetInputSourceProperty(source, kTISPropertyUnicodeKeyLayoutData)
        else { return nil }
        let layoutData = Unmanaged<CFData>.fromOpaque(property).takeUnretainedValue() as Data
        return layoutData.withUnsafeBytes { raw -> CGKeyCode? in
            guard let layout = raw.bindMemory(to: UCKeyboardLayout.self).baseAddress else {
                return nil
            }
            for code in 0..<128 {
                var deadKeys: UInt32 = 0
                var length = 0
                var chars = [UniChar](repeating: 0, count: 4)
                let status = UCKeyTranslate(
                    layout, UInt16(code), UInt16(kUCKeyActionDown), 0, UInt32(LMGetKbdType()),
                    OptionBits(kUCKeyTranslateNoDeadKeysBit), &deadKeys, chars.count, &length,
                    &chars)
                if status == noErr, length == 1,
                    String(utf16CodeUnits: chars, count: 1) == character
                {
                    return CGKeyCode(code)
                }
            }
            return nil
        }
    }
}
