// `app-key` on Windows: key names ("Return", "alt+f", "a") parsed into a virtual key, posted as window messages to the app's focused control.
//
// A posted key message never passes through the system's keyboard state, and an app reads Ctrl,
// Shift and the Windows key from that live state (the user's own keys), so a combination with them
// can't reach a window in the background: it is refused (`modifiers_unsupported`) rather than sent
// as the bare key. Alt travels in the message itself. A character is posted as the character.
using System.Text;
using System.Text.Json.Nodes;

internal sealed record KeyCombo(int VirtualKey, bool Extended, char? Character, bool Alt, bool Ctrl, bool Shift, bool Win)
{
    private static readonly Dictionary<string, string> Modifiers = new()
    {
        ["cmd"] = "win", ["command"] = "win", ["meta"] = "win", ["super"] = "win",
        ["shift"] = "shift", ["alt"] = "alt", ["option"] = "alt", ["opt"] = "alt",
        ["ctrl"] = "ctrl", ["control"] = "ctrl", ["fn"] = "fn",
    };

    /// Virtual keys, and whether each is an extended key (the arrows and the block above them).
    private static readonly Dictionary<string, (int Key, bool Extended)> Named = new()
    {
        ["return"] = (0x0D, false), ["enter"] = (0x0D, false), ["kpenter"] = (0x0D, true),
        ["tab"] = (0x09, false), ["space"] = (0x20, false), ["backspace"] = (0x08, false),
        ["delete"] = (0x08, false), ["forwarddelete"] = (0x2E, true), ["escape"] = (0x1B, false),
        ["esc"] = (0x1B, false), ["left"] = (0x25, true), ["up"] = (0x26, true), ["right"] = (0x27, true),
        ["down"] = (0x28, true), ["home"] = (0x24, true), ["end"] = (0x23, true), ["pageup"] = (0x21, true),
        ["pagedown"] = (0x22, true), ["f1"] = (0x70, false), ["f2"] = (0x71, false), ["f3"] = (0x72, false),
        ["f4"] = (0x73, false), ["f5"] = (0x74, false), ["f6"] = (0x75, false), ["f7"] = (0x76, false),
        ["f8"] = (0x77, false), ["f9"] = (0x78, false), ["f10"] = (0x79, false), ["f11"] = (0x7A, false),
        ["f12"] = (0x7B, false),
    };

    /// Whether Windows can deliver it to a window in the background (see the file's first lines).
    public bool ReachesBackground => !Ctrl && !Win && !(Shift && Character is null);

    /// Modifiers and one key joined by "+", names ignoring case, "_" and "-" ("Page_Down",
    /// "alt+f"). A single character is the key that types it in the user's layout, Shift added for a
    /// capital letter. `fn` has no Windows key and adds nothing. Null for an unknown name.
    public static KeyCombo? Parse(string spec)
    {
        var parts = spec.Length == 1 ? new[] { spec } : spec.Split('+');
        var key = parts[^1];
        if (key.Length == 0) return null;
        var held = new HashSet<string>();
        foreach (var part in parts[..^1])
        {
            if (!Modifiers.TryGetValue(Normal(part), out var modifier)) return null;
            held.Add(modifier);
        }
        bool alt = held.Contains("alt"), ctrl = held.Contains("ctrl"), shift = held.Contains("shift"), win = held.Contains("win");
        if (Named.TryGetValue(Normal(key), out var named))
            return new KeyCombo(named.Key, named.Extended, null, alt, ctrl, shift, win);
        if (key.Length != 1) return null;
        var scan = AppWin32.VkKeyScanEx(key[0], AppWin32.GetKeyboardLayout(0));
        if (scan == -1) return null;
        var capital = char.ToLowerInvariant(key[0]) != key[0];
        return new KeyCombo(scan & 0xFF, false, key[0], alt, ctrl, shift || capital, win);
    }

    /// Posts the key to the control the app's last click, press or app-type used, else the one its
    /// thread keeps focus in: the character itself (WM_CHAR), or the key down and up (WM_SYS* with
    /// Alt), which the app's own message loop turns into characters as a typed key would be.
    public static JsonObject Press(int pid, KeyCombo combo)
    {
        AppTarget.App(pid);
        var target = AppInput.KeyWindow(pid);
        var thread = Win32.GetWindowThreadProcessId(target, out _);
        var layout = AppWin32.GetKeyboardLayout(thread);
        var scan = AppWin32.MapVirtualKey((uint)combo.VirtualKey, AppWin32.MAPVK_VK_TO_VSC);
        var flags = 1u | (scan << 16) | (combo.Extended ? 1u << 24 : 0) | (combo.Alt ? 1u << 29 : 0);
        bool posted;
        if (combo.Character is { } character && !combo.Alt)
        {
            var typed = combo.Shift ? Shifted(character, combo.VirtualKey, scan, layout) : character;
            posted = AppWin32.PostMessage(target, AppWin32.WM_CHAR, (IntPtr)typed, Lparam(flags));
        }
        else
        {
            var (down, up) = combo.Alt ? (AppWin32.WM_SYSKEYDOWN, AppWin32.WM_SYSKEYUP) : (AppWin32.WM_KEYDOWN, AppWin32.WM_KEYUP);
            // A release says the key was down (bit 30) and is going up (bit 31).
            posted = AppWin32.PostMessage(target, down, (IntPtr)combo.VirtualKey, Lparam(flags))
                && AppWin32.PostMessage(target, up, (IntPtr)combo.VirtualKey, Lparam(flags | 1u << 30 | 1u << 31));
        }
        return posted ? AppCommands.Via("events") : throw new Refusal("input_failed");
    }

    /// The character Shift and this key type in the app's layout: "a" gives "A", "1" gives "!" on a US layout.
    private static char Shifted(char character, int virtualKey, uint scan, IntPtr layout)
    {
        if (char.ToUpperInvariant(character) != character) return char.ToUpperInvariant(character);
        var state = new byte[256];
        state[AppWin32.VK_SHIFT] = 0x80;
        var typed = new StringBuilder(4);
        // Flag 4: leave the keyboard's dead-key state as it was.
        return AppWin32.ToUnicodeEx((uint)virtualKey, scan, state, typed, typed.Capacity, 4, layout) == 1
            ? typed[0]
            : character;
    }

    private static IntPtr Lparam(uint flags) => (IntPtr)unchecked((int)flags);

    private static string Normal(string name) => name.ToLowerInvariant().Replace("_", "").Replace("-", "");
}
