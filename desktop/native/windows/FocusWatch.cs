// `watch-focus` on Windows: focus.app, focus.window and focus.title events as the user moves between apps, windows and tabs.
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

/// WinEvent hooks out of context, on a thread of their own with a message loop, which Windows
/// delivers them through: the foreground window changing says another app or window came to the
/// front, and the foreground window's name changing says its title did. The name hook is moved to
/// each new front window's process, so other apps' many name changes never reach the helper.
/// Events are written only while it is on.
internal static class FocusWatch
{
    private const uint EVENT_SYSTEM_FOREGROUND = 0x0003;
    private const uint EVENT_OBJECT_NAMECHANGE = 0x800C;
    private const uint WINEVENT_OUTOFCONTEXT = 0x0000;
    private const uint WINEVENT_SKIPOWNPROCESS = 0x0002;
    private const int OBJID_WINDOW = 0;
    private const int CHILDID_SELF = 0;

    private delegate void WinEventProc(
        IntPtr hook, uint eventType, IntPtr window, int objectId, int childId, uint thread, uint time);

    private static readonly object Gate = new();
    // Pinned: a hook's delegate must outlive the hook.
    private static readonly WinEventProc Proc = OnEvent;
    private static Thread? thread;
    private static uint threadId;

    // Read and written only on the watch thread.
    private static IntPtr nameHook;
    private static uint hookedProcess;
    private static IntPtr window;
    private static int pid;
    private static string? lastTitle;
    // A Store app's frame that came to the front holding no app: one coming back from minimized,
    // before the frame takes the app's window back. It is read again every FrameLookEvery ms while
    // it stays in front, for up to FrameWait.
    private static IntPtr emptyFrame;
    private static DateTime waitUntil;
    private static UIntPtr waitTimer;
    private const uint FrameLookEvery = 50;
    private static readonly TimeSpan FrameWait = TimeSpan.FromSeconds(2);
    private const uint WM_TIMER = 0x0113;

    /// On: follows the front window from now; a second `on` changes nothing. Off: stops all three
    /// events.
    public static JsonObject Turn(bool on)
    {
        lock (Gate)
        {
            if (!on)
            {
                if (thread is not null)
                {
                    Win32.PostThreadMessage(threadId, Win32.WM_QUIT, IntPtr.Zero, IntPtr.Zero);
                    // Waited out, not cut off: a watch still going would write events after `off`,
                    // and its end would unhook the next one's. Its longest step is an app's Start
                    // menu name, which gives up after 1.5 s (StartMenu.LookupTimeout).
                    thread.Join();
                    thread = null;
                }
            }
            else if (thread is null) Start();
            return new JsonObject { ["ok"] = true };
        }
    }

    private static void Start()
    {
        using var ready = new ManualResetEventSlim();
        thread = new Thread(() =>
        {
            threadId = Win32.GetCurrentThreadId();
            var foreground = SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, IntPtr.Zero, Proc, 0, 0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);
            var (front, app) = Front.Foreground();
            pid = app?.Id ?? 0;
            Follow(front);
            ready.Set();
            while (Win32.GetMessage(out var message, IntPtr.Zero, 0, 0) > 0)
            {
                if (message.message == WM_TIMER && message.hwnd == IntPtr.Zero && message.wParam == (IntPtr)waitTimer)
                {
                    LookAgain();
                    continue;
                }
                Win32.TranslateMessage(ref message);
                Win32.DispatchMessage(ref message);
            }
            StopWaiting();
            UnhookWinEvent(foreground);
            Follow(IntPtr.Zero);
            pid = 0;
        }) { IsBackground = true, Name = "focus watch" };
        thread.Start();
        ready.Wait();
    }

    private static void OnEvent(IntPtr hook, uint eventType, IntPtr changed, int objectId, int childId, uint thread, uint time)
    {
        if (changed == IntPtr.Zero) return;
        if (eventType == EVENT_OBJECT_NAMECHANGE)
        {
            if (changed != window || objectId != OBJID_WINDOW || childId != CHILDID_SELF) return;
            var title = Front.Title(changed);
            if (title == lastTitle) return;
            lastTitle = title;
            Emit("focus.title", title);
            return;
        }
        if (eventType != EVENT_SYSTEM_FOREGROUND || changed == window) return;
        StopWaiting();
        if (Front.AppOf(changed) is { } app) Announce(changed, app);
        else
        {
            emptyFrame = changed;
            waitUntil = DateTime.UtcNow + FrameWait;
            waitTimer = SetTimer(IntPtr.Zero, UIntPtr.Zero, FrameLookEvery, IntPtr.Zero);
        }
    }

    /// Reads the empty frame in front again, announcing its app once the frame holds it.
    private static void LookAgain()
    {
        if (emptyFrame == IntPtr.Zero) return;
        if (Win32.GetForegroundWindow() != emptyFrame || DateTime.UtcNow > waitUntil) StopWaiting();
        else if (Front.AppOf(emptyFrame) is { } app)
        {
            var frame = emptyFrame;
            StopWaiting();
            Announce(frame, app);
        }
    }

    private static void StopWaiting()
    {
        if (waitTimer != UIntPtr.Zero) KillTimer(IntPtr.Zero, waitTimer);
        waitTimer = UIntPtr.Zero;
        emptyFrame = IntPtr.Zero;
    }

    private static void Announce(IntPtr changed, Process app)
    {
        Follow(changed);
        if (app.Id == pid)
        {
            Emit("focus.window", lastTitle);
            return;
        }
        pid = app.Id;
        Output.Line(new JsonObject { ["event"] = "focus.app", ["app"] = Front.AppName(app), ["pid"] = app.Id });
    }

    private static void Emit(string name, string? title)
    {
        var line = new JsonObject { ["event"] = name, ["pid"] = pid };
        if (title is not null) line["title"] = title;
        Output.Line(line);
    }

    /// Watches `next`'s title through a name hook on the process that owns it (a Store app's frame
    /// is ApplicationFrameHost's); zero stops watching any.
    private static void Follow(IntPtr next)
    {
        window = next;
        lastTitle = next == IntPtr.Zero ? null : Front.Title(next);
        uint owner = 0;
        if (next != IntPtr.Zero) Win32.GetWindowThreadProcessId(next, out owner);
        if (owner == hookedProcess && (nameHook != IntPtr.Zero || owner == 0)) return;
        if (nameHook != IntPtr.Zero) UnhookWinEvent(nameHook);
        nameHook = owner == 0 ? IntPtr.Zero
            : SetWinEventHook(EVENT_OBJECT_NAMECHANGE, EVENT_OBJECT_NAMECHANGE, IntPtr.Zero, Proc, owner, 0, WINEVENT_OUTOFCONTEXT);
        hookedProcess = owner;
    }

    [DllImport("user32.dll")]
    private static extern IntPtr SetWinEventHook(
        uint eventMin, uint eventMax, IntPtr module, WinEventProc proc, uint process, uint thread, uint flags);

    [DllImport("user32.dll")]
    private static extern bool UnhookWinEvent(IntPtr hook);

    // A thread timer: no window and no callback, its WM_TIMER read off the watch thread's queue.
    [DllImport("user32.dll")]
    private static extern UIntPtr SetTimer(IntPtr window, UIntPtr id, uint milliseconds, IntPtr callback);

    [DllImport("user32.dll")]
    private static extern bool KillTimer(IntPtr window, UIntPtr id);
}
