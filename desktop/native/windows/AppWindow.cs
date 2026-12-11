// The app and window an app-* command drives, and the 1280×800 canvas its coordinates are in.
//
// Every frame and point here is in physical pixels, as the rest of the Windows helper reports them.
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;
using ScreenPoint = System.Windows.Point;
using ScreenRect = System.Windows.Rect;

internal sealed class Refusal(string code) : Exception(code)
{
    public string Code { get; } = code;
}

/// A top-level window and the app it belongs to (a Store app's, not ApplicationFrameHost's).
internal readonly record struct TopWindow(IntPtr Handle, int Pid)
{
    /// Every top-level window, in z-order (the frontmost first). An ApplicationFrameHost frame
    /// holding no app's window is left out: a minimized Store app's frame lets go of it, and the
    /// app's own window, a top-level one again, stands for the app.
    public static List<TopWindow> All()
    {
        var windows = new List<TopWindow>();
        AppWin32.EnumWindows((handle, _) =>
        {
            Win32.GetWindowThreadProcessId(handle, out var pid);
            if (AppWin32.ClassOf(handle) == "ApplicationFrameWindow")
            {
                if (Front.HostedApp(handle, (int)pid) is { } hosted) pid = (uint)hosted.Id;
                else if (IsFrameHost((int)pid)) return true;
            }
            windows.Add(new TopWindow(handle, (int)pid));
            return true;
        }, IntPtr.Zero);
        return windows;
    }

    private static bool IsFrameHost(int pid)
    {
        try
        {
            using var process = Process.GetProcessById(pid);
            return process.ProcessName.Equals("ApplicationFrameHost", StringComparison.OrdinalIgnoreCase);
        }
        catch (ArgumentException) { return false; }
    }

    /// A window the taskbar shows a button for, minimized or not: Atlas's analog of a Dock app.
    public bool OnTaskbar()
    {
        if (!Win32.IsWindowVisible(Handle) || IsToolWindow || AppWin32.GetWindow(Handle, AppWin32.GW_OWNER) != IntPtr.Zero)
            return false;
        var cloaked = AppWin32.Cloaked(Handle);
        return (cloaked == 0 || cloaked == AppWin32.DWM_CLOAKED_SHELL)
            && (Win32.IsIconic(Handle) || Front.Frame(Handle) is not null);
    }

    /// A floating palette, tooltip or menu, which the taskbar and Alt+Tab leave out.
    public bool IsToolWindow
    {
        get
        {
            var extended = AppWin32.GetWindowLong(Handle, AppWin32.GWL_EXSTYLE);
            return (extended & AppWin32.WS_EX_TOOLWINDOW) != 0 && (extended & AppWin32.WS_EX_APPWINDOW) == 0;
        }
    }
}

/// One of the app's windows on screen. `Scale` is canvas pixels per screen pixel: the window is
/// drawn at the canvas's top-left at that scale, as large as fits in 1280×800.
internal sealed record AppWindow(IntPtr Handle, Win32.RECT Frame, string? Title, string Subrole)
{
    public const int CanvasWidth = 1280;
    public const int CanvasHeight = 800;
    public const string Standard = "standard";

    public long Id => (long)Handle;
    public int Width => Frame.Right - Frame.Left;
    public int Height => Frame.Bottom - Frame.Top;
    public double Scale => Math.Min((double)CanvasWidth / Width, (double)CanvasHeight / Height);

    /// The screen point under canvas pixel (x, y), or null past the drawn window.
    public ScreenPoint? Point(double x, double y)
    {
        var point = new ScreenPoint(Frame.Left + x / Scale, Frame.Top + y / Scale);
        if (x < 0 || y < 0 || point.X >= Frame.Right || point.Y >= Frame.Bottom) return null;
        return point;
    }

    public bool Contains(ScreenPoint point) =>
        point.X >= Frame.Left && point.X < Frame.Right && point.Y >= Frame.Top && point.Y < Frame.Bottom;

    /// The thread that owns the window, and so reads the messages posted to it.
    public uint ThreadId => Win32.GetWindowThreadProcessId(Handle, out _);

    /// The control the window's thread keeps keyboard focus in (Windows keeps one per thread, in
    /// front or not); zero when none.
    public IntPtr FocusedHandle()
    {
        var info = new AppWin32.GUITHREADINFO { cbSize = Marshal.SizeOf<AppWin32.GUITHREADINFO>() };
        return AppWin32.GetGUIThreadInfo(ThreadId, ref info) ? info.hwndFocus : IntPtr.Zero;
    }

    public JsonObject CanvasRect(ScreenRect rect) => new()
    {
        ["x"] = (int)Math.Round((rect.X - Frame.Left) * Scale),
        ["y"] = (int)Math.Round((rect.Y - Frame.Top) * Scale),
        ["width"] = (int)Math.Round(rect.Width * Scale),
        ["height"] = (int)Math.Round(rect.Height * Scale),
    };

    /// `id`, `title` (when any), `subrole` and the frame in screen pixels.
    public JsonObject Described()
    {
        var fields = new JsonObject
        {
            ["id"] = Id, ["x"] = Frame.Left, ["y"] = Frame.Top, ["width"] = Width, ["height"] = Height,
            ["subrole"] = Subrole,
        };
        if (!string.IsNullOrEmpty(Title)) fields["title"] = Title;
        return fields;
    }

    /// The app's windows on this desktop, frontmost first: shown, not minimized, not cloaked (on
    /// another virtual desktop), not a tool window. An owned window (a dialog) is a "dialog".
    public static List<AppWindow> All(int pid)
    {
        var windows = new List<AppWindow>();
        foreach (var top in TopWindow.All())
        {
            if (top.Pid != pid || AppWin32.Cloaked(top.Handle) != 0 || top.IsToolWindow) continue;
            if (Front.Frame(top.Handle) is not { } frame) continue;
            var owned = AppWin32.GetWindow(top.Handle, AppWin32.GW_OWNER) != IntPtr.Zero;
            windows.Add(new AppWindow(top.Handle, frame, Front.Title(top.Handle), owned ? "dialog" : Standard));
        }
        return windows;
    }

    /// The window `id` names, or else the frontmost standard window, else the frontmost one.
    public static AppWindow Resolve(int pid, long? id)
    {
        var windows = All(pid);
        if (id is { } wanted)
            return windows.FirstOrDefault(window => window.Id == wanted) ?? throw new Refusal("window_not_found");
        return Frontmost(windows) ?? throw new Refusal(AbsenceCode(pid));
    }

    /// Bring `pid` and its window onto this desktop: restore if minimized and bring forward.
    public static JsonObject Focus(int pid, long? id, Deadline deadline)
    {
        using var app = AppTarget.App(pid);
        var candidates = TopWindow.All().Where(top => top.Pid == pid && !top.IsToolWindow).ToList();
        TopWindow chosen;
        if (id is { } wanted)
        {
            chosen = candidates.FirstOrDefault(top => (long)top.Handle == wanted);
        }
        else
        {
            chosen = candidates.FirstOrDefault(top => top.OnTaskbar());
            if (chosen.Handle == IntPtr.Zero)
                chosen = candidates.FirstOrDefault(top => Win32.IsWindowVisible(top.Handle));
        }
        if (chosen.Handle == IntPtr.Zero)
            throw new Refusal(id is not null ? "window_not_found" : "no_window");
        if (Win32.IsIconic(chosen.Handle))
            AppWin32.ShowWindow(chosen.Handle, AppWin32.SW_RESTORE);
        AppWin32.BringWindowToTop(chosen.Handle);
        AppWin32.SetForegroundWindow(chosen.Handle);
        var waitUntil = Environment.TickCount64 + Math.Min(1500, Math.Max(200, deadline.Remaining));
        while (true)
        {
            var windows = All(pid);
            var matched = id is { } targetId
                ? windows.FirstOrDefault(w => w.Id == targetId)
                : Frontmost(windows);
            if (matched is not null)
            {
                var list = new JsonArray();
                foreach (var each in windows) list.Add(each.Described());
                return new JsonObject
                {
                    ["ok"] = true,
                    ["app"] = AppTarget.Describe(app),
                    ["window"] = matched.Described(),
                    ["windows"] = list,
                };
            }
            if (Environment.TickCount64 >= waitUntil) break;
            Thread.Sleep(50);
        }
        throw new Refusal(id is not null ? "window_not_found" : "no_window");
    }

    private static string AbsenceCode(int pid)
    {
        var candidates = TopWindow.All().Where(top => top.Pid == pid && !top.IsToolWindow).ToList();
        if (candidates.Any(top => Win32.IsWindowVisible(top.Handle) && Win32.IsIconic(top.Handle)))
            return "window_minimized";
        if (candidates.Any(top => AppWin32.Cloaked(top.Handle) == AppWin32.DWM_CLOAKED_SHELL))
            return "window_on_other_space";
        return "no_window";
    }

    /// The app's frontmost standard window, else its frontmost one; null when it shows none.
    public static AppWindow? Frontmost(int pid) => Frontmost(All(pid));

    private static AppWindow? Frontmost(List<AppWindow> windows) =>
        windows.FirstOrDefault(window => window.Subrole == Standard) ?? windows.FirstOrDefault();
}

/// The running app a request's `pid` names, checked in the contract's order: running, then not
/// an administrator's (Windows drops what a lower process sends it). Windows asks no permission.
internal static class AppTarget
{
    public static Process App(int pid)
    {
        Process app;
        try
        {
            app = Process.GetProcessById(pid);
            if (app.HasExited) throw new Refusal("app_not_running");
        }
        catch (ArgumentException) { throw new Refusal("app_not_running"); }
        catch (InvalidOperationException) { throw new Refusal("app_not_running"); }
        catch (Win32Exception) { app = Process.GetProcessById(pid); } // a protected process: running
        if (Front.OutranksUs((uint)pid)) throw new Refusal("elevated_window");
        return app;
    }

    /// `name`, `pid`, `bundle_id` (its executable's file name), `active` (in front) and `hidden`
    /// (no window shown on this desktop).
    public static JsonObject Describe(Process app)
    {
        var (_, front) = Front.Foreground();
        return new JsonObject
        {
            ["name"] = Front.AppName(app),
            ["pid"] = app.Id,
            ["bundle_id"] = app.ProcessName + ".exe",
            ["checks_bundle_id"] = true,
            ["active"] = front?.Id == app.Id,
            ["hidden"] = AppWindow.All(app.Id).Count == 0,
        };
    }
}
