// `app-key`'s key names: "Return", "cmd+shift+s", "a", parsed into a virtual keycode and modifier flags.
import Carbon
import CoreGraphics

struct KeyCombo {
    let keycode: CGKeyCode
    let flags: CGEventFlags

    private static let modifiers: [String: CGEventFlags] = [
        "cmd": .maskCommand, "command": .maskCommand, "meta": .maskCommand, "super": .maskCommand,
        "shift": .maskShift, "alt": .maskAlternate, "option": .maskAlternate, "opt": .maskAlternate,
        "ctrl": .maskControl, "control": .maskControl, "fn": .maskSecondaryFn,
    ]
    private static let named: [String: Int] = [
        "return": kVK_Return, "enter": kVK_Return, "kpenter": kVK_ANSI_KeypadEnter,
        "tab": kVK_Tab, "space": kVK_Space, "backspace": kVK_Delete, "delete": kVK_Delete,
        "forwarddelete": kVK_ForwardDelete, "escape": kVK_Escape, "esc": kVK_Escape,
        "left": kVK_LeftArrow, "right": kVK_RightArrow, "up": kVK_UpArrow, "down": kVK_DownArrow,
        "home": kVK_Home, "end": kVK_End, "pageup": kVK_PageUp, "pagedown": kVK_PageDown,
        "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4, "f5": kVK_F5, "f6": kVK_F6,
        "f7": kVK_F7, "f8": kVK_F8, "f9": kVK_F9, "f10": kVK_F10, "f11": kVK_F11, "f12": kVK_F12,
    ]

    /// Modifiers and one key joined by "+", names ignoring case, "_" and "-" ("Page_Down",
    /// "cmd+a"). A single character is the key that types it in the user's layout, Shift added
    /// for a capital letter. Nil for an unknown name.
    static func parse(_ spec: String) -> KeyCombo? {
        let parts = spec.count == 1 ? [spec] : spec.split(separator: "+").map(String.init)
        guard let key = parts.last, !key.isEmpty else { return nil }
        var flags: CGEventFlags = []
        for part in parts.dropLast() {
            guard let flag = modifiers[normal(part)] else { return nil }
            flags.insert(flag)
        }
        if let code = named[normal(key)] { return KeyCombo(keycode: CGKeyCode(code), flags: flags) }
        guard key.count == 1 else { return nil }
        let isCapital = key.lowercased() != key
        guard let code = Typing.keyCode(typing: key.lowercased()) else { return nil }
        return KeyCombo(keycode: code, flags: isCapital ? flags.union(.maskShift) : flags)
    }

    private static func normal(_ name: String) -> String {
        name.lowercased().replacingOccurrences(of: "_", with: "").replacingOccurrences(of: "-", with: "")
    }
}
