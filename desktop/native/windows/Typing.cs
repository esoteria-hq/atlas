// Typing into the front app (old Atlas packages/capture/native-win/Program.cs TextInput; old Atlas
// ADR-1402, ADR-1419): `insert-text` goes into a focused text field only (keys aimed anywhere else
// are commands: Gmail's `e` archives), never a line break (Enter sends in every chat box) and never
// into an administrator's window, which drops them silently; `paste` sends Ctrl+V. Either refuses
// with `elevated_window` there, so the text stays on the clipboard.
//
// A rich edit control in focus (Notepad's included) takes the text at its selection in one
// message: Windows 11 Notepad's rich edit turns a fast run of Unicode key events after a space into
// one character repeated ("The sssss"). Every other field, a classic edit included, gets key events,
// which keep the app's own rules: a numbers-only box takes only the digits.
//
// It writes only into the window and control it checked: another window can take the front while
// UI Automation answers, and keys sent then land there, where they are commands. So it reads the
// front window and its focused control before and after the checks, and refuses with
// `target_changed` when either moved; the app then leaves the text on the clipboard rather than
// pasting it into whatever is in front now.
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

internal static class Typing
{
    // Typing more Unicode events than this is slow enough to feel broken: paste instead.
    private const int MaxTypedChars = 4_000;
    private const int ReplyMs = 500;
    // A send that never gives up; 0xFFFFFFFF answered at once, timed out, on Windows 11.
    private const uint NoGivingUpMs = int.MaxValue;

    public static JsonObject Insert(string text, string? targetToken = null)
    {
        if (targetToken is not null && !CaptureTarget.MatchesInsert(targetToken))
            return Failure("target_changed");
        var target = Target();
        if (Front.OutranksUs()) return Failure("elevated_window");
        if (text.Length > MaxTypedChars || text.Contains('\n') || text.Contains('\r'))
            return Failure("not_insertable");
        switch (Front.FocusKind())
        {
            case "none": return Failure("no_focused_field");
            case "not_editable": return Failure("not_insertable");
        }
        if (Target() != target || (targetToken is not null && !CaptureTarget.MatchesInsert(targetToken)))
            return Failure("target_changed");
        var inserted = IsRichEdit(target.Focus) ? ReplaceSelection(target.Focus, text) : TypeUnicode(text);
        return inserted ? new JsonObject { ["ok"] = true } : Failure("not_confirmed");
    }

    public static JsonObject Paste(string? targetToken = null)
    {
        if (targetToken is not null && !CaptureTarget.MatchesInsert(targetToken))
            return Failure("target_changed");
        if (Front.OutranksUs()) return Failure("elevated_window");
        SendChord(Win32.VK_CONTROL, 'V');
        return new JsonObject { ["ok"] = true };
    }

    public static void SendChord(int modifier, char letter)
    {
        var inputs = new[] { Key(modifier, false), Key(letter, false), Key(letter, true), Key(modifier, true) };
        Win32.SendInput((uint)inputs.Length, inputs, Marshal.SizeOf<Win32.INPUT>());
    }

    /// The foreground window and its thread's focused control (zero when none).
    private static (IntPtr Window, IntPtr Focus) Target()
    {
        var window = Win32.GetForegroundWindow();
        return (window, FocusOf(window));
    }

    /// The thread's focused control for `window` (zero when none).
    internal static IntPtr FocusOf(IntPtr window)
    {
        var thread = Win32.GetWindowThreadProcessId(window, out _);
        var info = new AppWin32.GUITHREADINFO { cbSize = Marshal.SizeOf<AppWin32.GUITHREADINFO>() };
        return thread != 0 && AppWin32.GetGUIThreadInfo(thread, ref info) ? info.hwndFocus : IntPtr.Zero;
    }

    /// A rich edit: "RichEdit20W", "RICHEDIT50W", Notepad's "RichEditD2DPT" and Windows Forms'
    /// "WindowsForms10.RichEdit20W.app.0.1". Not a classic edit: EM_REPLACESEL there skips its
    /// numbers-only style and the app's own key filter.
    private static bool IsRichEdit(IntPtr control)
    {
        if (control == IntPtr.Zero) return false;
        var kind = AppWin32.ClassOf(control);
        return kind.StartsWith("RichEdit", StringComparison.OrdinalIgnoreCase)
            || kind.StartsWith("WindowsForms10.RichEdit", StringComparison.OrdinalIgnoreCase);
    }

    /// Replaces the selection in one undoable step. A send that times out drops the message when the
    /// app hadn't taken it up yet (busy) and inserts it anyway when it had (slow over the change), and
    /// neither its answer nor the caret can tell which. So this send never gives up, on a thread of
    /// its own: still waiting after ReplyMs, the text goes in once the app gets to it, as key events
    /// do in a busy app, and the answer is ok, since any other makes the app paste it a second time.
    /// False only when Windows refused the message.
    private static bool ReplaceSelection(IntPtr control, string text)
    {
        var sent = new TaskCompletionSource<bool>();
        new Thread(() => sent.SetResult(AppWin32.SendTextTimeout(control, AppWin32.EM_REPLACESEL, 1, text,
            AppWin32.SMTO_NORMAL, NoGivingUpMs, out _) != IntPtr.Zero)) { IsBackground = true }.Start();
        return !sent.Task.Wait(ReplyMs) || sent.Task.Result;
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
