// Native EDIT writes and selections without the UIA value provider's implicit focus changes.
using System.Diagnostics;
using System.Text;
using System.Windows.Automation;
using System.Windows.Automation.Text;
using ScreenPoint = System.Windows.Point;

internal static class AppEdit
{
    /// How long one message waits for the app to answer it.
    private const uint MessageMs = 500;
    /// How long a write and its read back take in all, from the start of the send.
    private const int WriteMs = 2000;
    private const int PasswordStyle = 0x20;
    private const int ReadOnlyStyle = 0x800;

    public static IntPtr? Handle(int pid, AutomationElement field)
    {
        var handle = new IntPtr(field.Current.NativeWindowHandle);
        if (handle == IntPtr.Zero) return null;
        var kind = AppWin32.ClassOf(handle);
        if (!kind.Equals("Edit", StringComparison.OrdinalIgnoreCase)
            && !kind.Contains(".EDIT.", StringComparison.OrdinalIgnoreCase)) return null;
        Owns(pid, handle);
        return handle;
    }

    public static string Read(int pid, IntPtr handle)
    {
        Owns(pid, handle);
        if (Send(handle, 0x000E, 0, 0) is not { } length || length < 0 || length > 1_000_000)
            throw new Refusal("not_confirmed");
        var text = ReadText(pid, handle, (int)length + 2, MessageMs);
        return text is not null && text.Length == length ? text : throw new Refusal("not_confirmed");
    }

    /// Send once even when delivery times out; only a complete readback proves success. An app
    /// draws the text it just took before it answers the read, so the reads wait for its answer
    /// until WriteMs after the send began, and the write ends by then whether the app answers or not.
    public static bool Write(int pid, IntPtr handle, string text, bool replaceSelection, string expected)
    {
        Owns(pid, handle);
        if ((AppWin32.GetWindowLong(handle, AppWin32.GWL_STYLE) & ReadOnlyStyle) != 0) return false;
        var message = replaceSelection ? AppWin32.EM_REPLACESEL : AppWin32.WM_SETTEXT;
        var elapsed = Stopwatch.StartNew();
        AppWin32.SendTextTimeout(handle, message, replaceSelection ? 1 : 0, text,
            AppWin32.SMTO_ABORTIFHUNG, MessageMs, out _);
        while (elapsed.Elapsed.TotalMilliseconds < WriteMs - 1)
        {
            var left = (uint)Math.Ceiling(WriteMs - elapsed.Elapsed.TotalMilliseconds);
            if (ReadText(pid, handle, expected.Length + 2, left) == expected) return true;
            Thread.Sleep(10);
        }
        throw new Refusal("not_confirmed");
    }

    private static string? ReadText(int pid, IntPtr handle, int capacity, uint timeout)
    {
        Owns(pid, handle);
        var text = new StringBuilder(capacity);
        return AppWin32.ReadTextTimeout(handle, 0x000D, capacity, text,
            AppWin32.SMTO_ABORTIFHUNG, timeout, out _) == IntPtr.Zero ? null : text.ToString();
    }

    /// Point/word/line ranges are read-only; only EM_SETSEL changes the app, never its focus.
    public static bool Select(int pid, AutomationElement field, ScreenPoint from, ScreenPoint? to, int clicks)
    {
        if (Handle(pid, field) is not { } handle) return false;
        if (field.Current.IsPassword) throw new Refusal("secure_field");
        if (!field.TryGetCurrentPattern(TextPattern.Pattern, out var found) || found is not TextPattern text)
            throw new Refusal("input_failed");
        var value = text.DocumentRange.GetText(-1);
        // EM_GETSEL's packed readback cannot verify offsets beyond 16 bits.
        if (value.Length > ushort.MaxValue) throw new Refusal("input_failed");
        var range = text.RangeFromPoint(from);
        if (clicks > 1) range.ExpandToEnclosingUnit(clicks == 2 ? TextUnit.Word : TextUnit.Line);
        var start = clicks == 1 ? Caret(text, from, value.Length) : Offset(text, range, TextPatternRangeEndpoint.Start);
        var end = to is { } endPoint ? Caret(text, endPoint, value.Length)
            : clicks == 1 ? start : Offset(text, range, TextPatternRangeEndpoint.End);
        if (start < 0 || end < 0 || start > value.Length || end > value.Length)
            throw new Refusal("input_failed");
        if (clicks == 2)
            while (end > start && char.IsWhiteSpace(value[end - 1])) end--;
        Owns(pid, handle);
        if (Send(handle, AppWin32.EM_SETSEL, start, end) is null
            || Send(handle, AppWin32.EM_GETSEL, 0, 0) is not { } selected
            || (selected & 0xFFFF) != Math.Min(start, end)
            || ((selected >> 16) & 0xFFFF) != Math.Max(start, end))
            throw new Refusal("not_confirmed");
        return true;
    }

    private static int Caret(TextPattern text, ScreenPoint point, int length)
    {
        if (length == 0) return 0;
        var character = text.RangeFromPoint(point);
        character.ExpandToEnclosingUnit(TextUnit.Character);
        var rectangles = character.GetBoundingRectangles();
        if (rectangles.Length != 1 || rectangles[0].IsEmpty) throw new Refusal("input_failed");
        var rectangle = rectangles[0];
        var after = point.X >= rectangle.Left + rectangle.Width / 2;
        return Offset(text, character, after ? TextPatternRangeEndpoint.End : TextPatternRangeEndpoint.Start);
    }

    private static int Offset(TextPattern text, TextPatternRange range, TextPatternRangeEndpoint edge)
    {
        var leading = text.DocumentRange.Clone();
        leading.MoveEndpointByRange(TextPatternRangeEndpoint.End, range, edge);
        return leading.GetText(-1).Length;
    }

    private static void Owns(int pid, IntPtr handle)
    {
        Win32.GetWindowThreadProcessId(handle, out var owner);
        if (owner != (uint)pid || !AppWin32.IsWindow(handle)) throw new Refusal("element_not_found");
        if ((AppWin32.GetWindowLong(handle, AppWin32.GWL_STYLE) & PasswordStyle) != 0)
            throw new Refusal("secure_field");
    }

    private static long? Send(IntPtr handle, uint message, int start, int end) =>
        AppWin32.SendMessageTimeout(handle, message, start, end, AppWin32.SMTO_ABORTIFHUNG, MessageMs,
            out var result) == IntPtr.Zero ? null : (long)result;
}
