// Typing into the front app (old Atlas packages/capture/native-win/Program.cs TextInput; old Atlas
// ADR-1402, ADR-1419): `insert-text` types Unicode events into a focused text field only (keys aimed
// anywhere else are commands: Gmail's `e` archives), never a line break (Enter sends in every chat
// box) and never into an administrator's window, which drops them silently; `paste` sends Ctrl+V.
// Either refuses with `elevated_window` there, so the text stays on the clipboard.
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class Typing
{
    // Typing more Unicode events than this is slow enough to feel broken: paste instead.
    private const int MaxTypedChars = 4_000;

    public static JsonObject Insert(string text)
    {
        if (Front.OutranksUs()) return Failure("elevated_window");
        if (text.Length > MaxTypedChars || text.Contains('\n') || text.Contains('\r'))
            return Failure("not_insertable");
        switch (Front.FocusKind())
        {
            case "none": return Failure("no_focused_field");
            case "not_editable": return Failure("not_insertable");
        }
        return TypeUnicode(text) ? new JsonObject { ["ok"] = true } : Failure("not_confirmed");
    }

    public static JsonObject Paste()
    {
        if (Front.OutranksUs()) return Failure("elevated_window");
        SendChord(Win32.VK_CONTROL, 'V');
        return new JsonObject { ["ok"] = true };
    }

    /// Ctrl and a letter, pressed and let go, as one batch.
    public static void SendChord(int modifier, char letter)
    {
        var inputs = new[] { Key(modifier, false), Key(letter, false), Key(letter, true), Key(modifier, true) };
        Win32.SendInput((uint)inputs.Length, inputs, Marshal.SizeOf<Win32.INPUT>());
    }

    /// False the moment Windows takes fewer events than it was handed.
    private static bool TypeUnicode(string text)
    {
        var inputs = new List<Win32.INPUT>();
        foreach (var each in text)
        {
            inputs.Add(Unicode(each, false));
            inputs.Add(Unicode(each, true));
            if (inputs.Count >= 512 && !Flush(inputs)) return false;
        }
        return inputs.Count == 0 || Flush(inputs);
    }

    private static bool Flush(List<Win32.INPUT> inputs)
    {
        var sent = Win32.SendInput((uint)inputs.Count, inputs.ToArray(), Marshal.SizeOf<Win32.INPUT>());
        var all = sent == inputs.Count;
        inputs.Clear();
        return all;
    }

    private static Win32.INPUT Key(int vk, bool up) => new()
    {
        type = Win32.INPUT_KEYBOARD,
        u = new Win32.INPUTUNION
        {
            ki = new Win32.KEYBDINPUT { wVk = (ushort)vk, dwFlags = up ? Win32.KEYEVENTF_KEYUP : 0 },
        },
    };

    private static Win32.INPUT Unicode(char each, bool up) => new()
    {
        type = Win32.INPUT_KEYBOARD,
        u = new Win32.INPUTUNION
        {
            ki = new Win32.KEYBDINPUT
            {
                wScan = each,
                dwFlags = Win32.KEYEVENTF_UNICODE | (up ? Win32.KEYEVENTF_KEYUP : 0),
            },
        },
    };

    private static JsonObject Failure(string error) => new() { ["ok"] = false, ["error"] = error };
}
