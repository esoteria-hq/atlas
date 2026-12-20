// Types into the focused app: an Accessibility insert with read-back, or a synthesized ⌘ shortcut (⌘V, Compose's ⌘C).
import ApplicationServices
import Carbon
import Foundation

enum Typing {
    /// Sets the focused field's selected text, then reads the field back: a Chromium or React field
    /// can accept the set and drop it. Fails `no_focused_field`, or `not_insertable` / `not_confirmed`
    /// (paste instead).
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

    private static let readbackTimeout: TimeInterval = 0.2
    private static let readbackPoll: TimeInterval = 0.025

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
        guard readbackConfirmed(focused, contains: text) else {
            return failure("not_confirmed")
        }
        return ["ok": true]
    }

    /// Wait briefly for async UI frameworks (React/Electron/CEF) to flush `kAXValueAttribute`.
    private static func readbackConfirmed(_ focused: AXUIElement, contains text: String) -> Bool {
        let deadline = Date().addingTimeInterval(readbackTimeout)
        while true {
            var valueRef: CFTypeRef?
            let status = AXUIElementCopyAttributeValue(
                focused, kAXValueAttribute as CFString, &valueRef)
            if status != .success { return true }
            guard let value = valueRef as? String else { return true }
            if value.contains(text) { return true }
            if Date() >= deadline { return false }
            Thread.sleep(forTimeInterval: readbackPoll)
        }
    }

    static func paste(target: String? = nil) -> [String: Any] {
        if let target, Target.field(for: target) == nil { return failure("target_changed") }
        guard CGPreflightPostEventAccess() else { return failure("accessibility_denied") }
        pressCommand(typing: "v", fallback: CGKeyCode(kVK_ANSI_V))
        return ["ok": true]
    }

    /// Posts ⌘ with the key that types `character` in the user's ASCII-capable layout, so Dvorak and
    /// AZERTY work too. Needs Accessibility; the caller checks it.
    static func pressCommand(typing character: String, fallback: CGKeyCode) {
        let key = keyCode(typing: character) ?? fallback
        let source = CGEventSource(stateID: .hidSystemState)
        for isDown in [true, false] {
            let event = CGEvent(keyboardEventSource: source, virtualKey: key, keyDown: isDown)
            event?.flags = .maskCommand
            event?.post(tap: .cghidEventTap)
        }
    }

    private static var cachedLayoutId: String?
    private static var cachedKeyCodes: [String: CGKeyCode] = [:]

    static func keyCode(typing character: String) -> CGKeyCode? {
        guard
            let source = TISCopyCurrentASCIICapableKeyboardLayoutInputSource()?
                .takeRetainedValue()
        else { return nil }
        let layoutId =
            TISGetInputSourceProperty(source, kTISPropertyInputSourceID).map {
                Unmanaged<CFString>.fromOpaque($0).takeUnretainedValue() as String
            }
        if let layoutId, layoutId == cachedLayoutId, let cached = cachedKeyCodes[character] {
            return cached
        }
        guard let property = TISGetInputSourceProperty(source, kTISPropertyUnicodeKeyLayoutData)
        else { return nil }
        let layoutData = Unmanaged<CFData>.fromOpaque(property).takeUnretainedValue() as Data
        let found = layoutData.withUnsafeBytes { raw -> CGKeyCode? in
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
        if let layoutId {
            if layoutId != cachedLayoutId {
                cachedLayoutId = layoutId
                cachedKeyCodes.removeAll(keepingCapacity: true)
            }
            if let found { cachedKeyCodes[character] = found }
        }
        return found
    }
}
