// Typing into the front app (old Atlas packages/capture/native-win/Program.cs TextInput; old Atlas
// ADR-1402, ADR-1419): `insert-text` goes into a focused text field only (keys aimed anywhere else
// are commands: Gmail's `e` archives), never a line break (Enter sends in every chat box) and never
// into an administrator's window, which drops them silently; `paste` sends Ctrl+V. Either refuses
// with `elevated_window` there, so the text stays on the clipboard.
//
// An edit or rich edit control in focus takes the text at its selection in one message, as
// `app-type` writes into an edit control: Windows 11 Notepad's rich edit turns a fast run of Unicode
// key events after a space into one character repeated ("The sssss"). Other fields get key events.
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class Typing
{
    // Typing more Unicode events than this is slow enough to feel broken: paste instead.
    private const int MaxTypedChars = 4_000;
    private const uint ReplyMs = 500;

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
        var inserted = FocusedTextControl() is { } control ? ReplaceSelection(control, text) : TypeUnicode(text);
        return inserted ? new JsonObject { ["ok"] = true } : Failure("not_confirmed");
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

    /// The foreground thread's focused control when it is one that takes EM_REPLACESEL: "Edit",
    /// "RichEdit20W", "RICHEDIT50W", Notepad's "RichEditD2DPT", and Windows Forms'
    /// "WindowsForms10.EDIT.app.0.1" and "WindowsForms10.RichEdit20W.app.0.1".
    private static IntPtr? FocusedTextControl()
    {
        var thread = Win32.GetWindowThreadProcessId(Win32.GetForegroundWindow(), out _);
        var info = new AppWin32.GUITHREADINFO { cbSize = Marshal.SizeOf<AppWin32.GUITHREADINFO>() };
        if (thread == 0 || !AppWin32.GetGUIThreadInfo(thread, ref info) || info.hwndFocus == IntPtr.Zero) return null;
        var kind = AppWin32.ClassOf(info.hwndFocus);
        var named = kind.Equals("Edit", StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("RichEdit", StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.EDIT.", StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.RichEdit", StringComparison.OrdinalIgnoreCase);
        return named ? info.hwndFocus : null;
    }

    /// Replaces the selection, undoably, and confirms the caret moved to just past the text. Sent
    /// once even when the control is slow to answer: a second try could insert the text twice.
    private static bool ReplaceSelection(IntPtr control, string text)
    {
        if (Selection(control) is not { } before) return false;
        AppWin32.SendTextTimeout(control, AppWin32.EM_REPLACESEL, 1, text, AppWin32.SMTO_ABORTIFHUNG, ReplyMs, out _);
        var caret = before.Start + text.Length;
        var waited = Stopwatch.StartNew();
        while (true)
        {
            if (Selection(control) == (caret, caret)) return true;
            if (waited.ElapsedMilliseconds >= ReplyMs) return false;
            Thread.Sleep(10);
        }
    }

    private static (int Start, int End)? Selection(IntPtr control) =>
        AppWin32.SelectionTimeout(control, AppWin32.EM_GETSEL, out var start, out var end,
            AppWin32.SMTO_ABORTIFHUNG, ReplyMs, out _) == IntPtr.Zero ? null : (start, end);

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
