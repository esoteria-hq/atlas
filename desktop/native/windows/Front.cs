// The foreground window and what is focused in it (old Atlas packages/capture/native-win/Program.cs
// Windows, Selection): its app (a Store app unwrapped from ApplicationFrameHost, old Atlas
// ADR-1416), title, frame, whether it runs as administrator (Windows then drops every keystroke
// Atlas sends it, old Atlas ADR-1419), and the focused control's kind through UI Automation, each
// probe bounded so a hung provider costs time, never a stuck press.
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;

internal static class Front
{
    public static (IntPtr Window, Process? App) Foreground()
    {
        var window = Win32.GetForegroundWindow();
        return (window, window == IntPtr.Zero ? null : AppOf(window));
    }

    /// The window's app, a Store app's rather than its ApplicationFrameHost frame's; none when the
    /// process is gone, or for a frame holding no app (a minimized Store app's, which can stay in
    /// front and which `app-list` leaves out too).
    public static Process? AppOf(IntPtr window)
    {
        Win32.GetWindowThreadProcessId(window, out var pid);
        Process app;
        try { app = Process.GetProcessById((int)pid); }
        catch { return null; }
        return app.ProcessName.Equals("ApplicationFrameHost", StringComparison.OrdinalIgnoreCase)
            ? HostedApp(window, app.Id)
            : app;
    }

    /// The name the user knows it by: a Store app's Start menu name ("Notepad"), else the product
    /// name ("Google Chrome", "Microsoft Edge"), else the image name.
    public static string AppName(Process app)
    {
        if (StartMenu.NameOf(app) is { } listed) return listed;
        try
        {
            var path = app.MainModule?.FileName;
            if (!string.IsNullOrEmpty(path))
            {
                var description = FileVersionInfo.GetVersionInfo(path).FileDescription;
                if (!string.IsNullOrWhiteSpace(description)) return description.Trim();
            }
        }
        catch { }
        return app.ProcessName;
    }

    public static string? Title(IntPtr window)
    {
        var length = Win32.GetWindowTextLength(window);
        if (length <= 0) return null;
        var text = new StringBuilder(length + 1);
        Win32.GetWindowText(window, text, text.Capacity);
        return text.Length > 0 ? text.ToString() : null;
    }

    /// Its frame on screen in physical pixels, without the drop shadow; null when minimized.
    public static Win32.RECT? Frame(IntPtr window)
    {
        if (Win32.IsIconic(window) || !Win32.IsWindowVisible(window)) return null;
        if (Win32.DwmGetWindowAttribute(window, Win32.DWMWA_EXTENDED_FRAME_BOUNDS, out var frame,
                Marshal.SizeOf<Win32.RECT>()) == 0 && frame.Right > frame.Left && frame.Bottom > frame.Top)
            return frame;
        return Win32.GetWindowRect(window, out var rect) && rect.Right > rect.Left ? rect : null;
    }

    /// The foreground window's process is elevated while this one is not.
    public static bool OutranksUs()
    {
        var window = Win32.GetForegroundWindow();
        if (window == IntPtr.Zero) return false;
        Win32.GetWindowThreadProcessId(window, out var pid);
        return OutranksUs(pid);
    }

    /// The process is elevated while this one is not; a token Windows won't let us read belongs to
    /// a higher integrity level, so it counts too.
    public static bool OutranksUs(uint pid)
    {
        try
        {
            if (Elevated(Win32.GetCurrentProcess()) == true) return false;
            var handle = Win32.OpenProcess(Win32.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (handle == IntPtr.Zero) return false;
            try { return Elevated(handle) != false; }
            finally { Win32.CloseHandle(handle); }
        }
        catch { return false; }
    }

    /// The focused control is a password field (Win32 ES_PASSWORD, a browser's type=password, a
    /// PasswordBox): Windows' answer to the Mac's secure input. A hung provider answers false.
    public static bool FocusIsPassword() =>
        Bounded(() => AutomationElement.FocusedElement?.Current.IsPassword == true);

    /// What typing would land in: "editable", "not_editable" or "none" (nothing focused).
    public static string FocusKind() => Bounded(() =>
    {
        var focused = AutomationElement.FocusedElement;
        if (focused is null) return "none";
        if (focused.TryGetCurrentPattern(ValuePattern.Pattern, out var value) && value is ValuePattern vp)
            return vp.Current.IsReadOnly ? "not_editable" : "editable";
        if (focused.TryGetCurrentPattern(TextPattern.Pattern, out var text) && text is TextPattern tp)
            return tp.DocumentRange.GetAttributeValue(TextPattern.IsReadOnlyAttribute) is false
                ? "editable"
                : "not_editable";
        return "not_editable";
    }, "none");

    /// The focused control's highlighted text through UI Automation; empty when none.
    public static string SelectedText() => Bounded(() =>
    {
        var focused = AutomationElement.FocusedElement;
        if (focused is null || !focused.TryGetCurrentPattern(TextPattern.Pattern, out var pattern)
            || pattern is not TextPattern text) return "";
        var selected = new StringBuilder();
        foreach (var range in text.GetSelection()) selected.Append(range.GetText(-1));
        return selected.ToString();
    }, "");

    private static T Bounded<T>(Func<T> probe, T otherwise = default!)
    {
        var run = Task.Run(() =>
        {
            try { return probe(); }
            catch { return otherwise; }
        });
        return run.Wait(1_500) ? run.Result : otherwise;
    }

    /// The Store app an ApplicationFrameHost window hosts: the first child window of another process.
    public static Process? HostedApp(IntPtr frame, int framePid)
    {
        Process? found = null;
        Win32.EnumChildWindows(frame, (child, _) =>
        {
            Win32.GetWindowThreadProcessId(child, out var pid);
            if (pid == 0 || pid == framePid) return true;
            try { found = Process.GetProcessById((int)pid); } catch { }
            return false;
        }, IntPtr.Zero);
        return found;
    }

    private static bool? Elevated(IntPtr process)
    {
        if (!Win32.OpenProcessToken(process, Win32.TOKEN_QUERY, out var token)) return null;
        try
        {
            return Win32.GetTokenInformation(token, Win32.TokenElevation, out var elevated, 4, out _)
                ? elevated != 0
                : null;
        }
        finally { Win32.CloseHandle(token); }
    }
}
