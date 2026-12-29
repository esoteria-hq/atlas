// Foreground full-desktop screen-control commands on Windows (`screen-*` and `watch-screen-input`):
// primary display screenshot with Atlas window masking, global SendInput pointer/keyboard events
// tagged with `ScreenCommands.SyntheticTag`, UI Automation hit-testing, and low-level input watch.
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;
using System.Windows.Automation;
using System.Windows.Forms;

internal static class ScreenCommands
{
    /// Magic `dwExtraInfo` tag ("ATLS") stamped on every foreground event Atlas injects so
    /// `watch-screen-input` marks Atlas's own synthetic input as `synthetic: true`.
    public static readonly UIntPtr SyntheticTag = (UIntPtr)0x41544C53UL;

    public static readonly HashSet<string> Names =
    [
        "watch-screen-input",
        "screen-screenshot",
        "screen-click",
        "screen-drag",
        "screen-move",
        "screen-scroll",
        "screen-key",
        "screen-type",
        "screen-hit-test",
    ];

    private const int DragSteps = 12;
    private const int LongestEdge = 1400;
    private const int LongestText = 20_000;

    public static JsonObject Handle(string cmd, JsonObject request)
    {
        try
        {
            return Dispatch(cmd, request);
        }
        catch (Refusal refusal)
        {
            return new JsonObject { ["ok"] = false, ["error"] = refusal.Code };
        }
        catch
        {
            return new JsonObject { ["ok"] = false, ["error"] = "bad_request" };
        }
    }

    private static JsonObject Dispatch(string cmd, JsonObject request)
    {
        switch (cmd)
        {
            case "watch-screen-input":
                if (request["on"] is not JsonValue onNode || !onNode.TryGetValue<bool>(out var on))
                    throw new Refusal("bad_request");
                return ScreenInputWatch.Turn(on);
            case "screen-screenshot":
                return Screenshot(ParseRects(request["atlas_rects"]), ReadOptionalInt(request, "atlas_pid"));
            case "screen-click":
                var cx = ReadDouble(request, "x");
                var cy = ReadDouble(request, "y");
                var clicks = ReadOptionalInt(request, "clicks") ?? 1;
                if (clicks < 1 || clicks > 3) throw new Refusal("bad_request");
                return Click(cx, cy, ReadButton(request), clicks);
            case "screen-drag":
                var from = ParsePoint(request["from"]);
                var to = ParsePoint(request["to"]);
                return Drag(from, to, ReadButton(request));
            case "screen-move":
                return Move(ReadDouble(request, "x"), ReadDouble(request, "y"));
            case "screen-scroll":
                var sx = ReadDouble(request, "x");
                var sy = ReadDouble(request, "y");
                var dir = ReadString(request, "direction");
                var amount = ReadOptionalInt(request, "amount") ?? 3;
                if (amount < 1 || amount > 50) throw new Refusal("bad_request");
                return Scroll(sx, sy, dir, amount);
            case "screen-key":
                var spec = ReadString(request, "key");
                var combo = KeyCombo.Parse(spec) ?? throw new Refusal("unknown_key");
                return PressKey(combo);
            case "screen-type":
                var text = ReadString(request, "text");
                if (text.Length > LongestText) throw new Refusal("bad_request");
                return TypeText(text);
            case "screen-hit-test":
                return HitTest(ReadDouble(request, "x"), ReadDouble(request, "y"));
            default:
                return new JsonObject { ["ok"] = false, ["error"] = "unknown_command" };
        }
    }

    private static double ReadDouble(JsonObject obj, string key)
    {
        if (obj[key] is JsonValue v && v.TryGetValue<double>(out var n)) return n;
        throw new Refusal("bad_request");
    }

    private static int? ReadOptionalInt(JsonObject obj, string key)
    {
        if (obj[key] is null) return null;
        if (obj[key] is JsonValue v && v.TryGetValue<int>(out var n)) return n;
        throw new Refusal("bad_request");
    }

    private static string ReadString(JsonObject obj, string key)
    {
        if (obj[key] is JsonValue v && v.TryGetValue<string>(out var s) && s.Length > 0) return s;
        throw new Refusal("bad_request");
    }

    private static string ReadButton(JsonObject obj)
    {
        if (obj["button"] is null) return "left";
        var button = ReadString(obj, "button");
        if (button is not ("left" or "right" or "middle")) throw new Refusal("bad_request");
        return button;
    }

    private static (double X, double Y) ParsePoint(JsonNode? node)
    {
        if (node is not JsonObject obj) throw new Refusal("bad_request");
        return (ReadDouble(obj, "x"), ReadDouble(obj, "y"));
    }

    private static List<RectangleF> ParseRects(JsonNode? node)
    {
        var rects = new List<RectangleF>();
        if (node is null) return rects;
        if (node is not JsonArray arr) throw new Refusal("bad_request");
        foreach (var item in arr)
        {
            if (item is not JsonObject obj) throw new Refusal("bad_request");
            rects.Add(new RectangleF(
                (float)ReadDouble(obj, "x"),
                (float)ReadDouble(obj, "y"),
                (float)ReadDouble(obj, "width"),
                (float)ReadDouble(obj, "height")));
        }
        return rects;
    }

    private static JsonObject Screenshot(List<RectangleF> atlasRects, int? atlasPid)
    {
        var screen = Screen.PrimaryScreen ?? throw new Refusal("capture_failed");
        var bounds = screen.Bounds;
        if (bounds.Width <= 0 || bounds.Height <= 0) throw new Refusal("capture_failed");
        var scale = Math.Min(1.0, (double)LongestEdge / Math.Max(bounds.Width, bounds.Height));
        var outWidth = Math.Max(1, (int)Math.Round(bounds.Width * scale));
        var outHeight = Math.Max(1, (int)Math.Round(bounds.Height * scale));
        var excludedRects = ExposedAtlasRects(atlasRects, atlasPid);

        using var raw = new Bitmap(bounds.Width, bounds.Height, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(raw))
            g.CopyFromScreen(bounds.Left, bounds.Top, 0, 0, bounds.Size, CopyPixelOperation.SourceCopy);

        using var scaled = new Bitmap(outWidth, outHeight, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(scaled))
        {
            g.DrawImage(raw, new Rectangle(0, 0, outWidth, outHeight),
                new Rectangle(0, 0, raw.Width, raw.Height), GraphicsUnit.Pixel);
            using var maskBrush = new SolidBrush(Color.FromArgb(20, 20, 26));
            foreach (var rect in excludedRects)
            {
                g.FillRectangle(
                    maskBrush,
                    (float)((rect.X - bounds.Left) * scale),
                    (float)((rect.Y - bounds.Top) * scale),
                    (float)(rect.Width * scale),
                    (float)(rect.Height * scale));
            }
        }
        var jpeg = WindowPicture.Jpeg(scaled) ?? throw new Refusal("capture_failed");
        var excludedJson = new JsonArray();
        foreach (var rect in excludedRects)
        {
            excludedJson.Add(new JsonObject
            {
                ["x"] = Math.Round(rect.X, 1),
                ["y"] = Math.Round(rect.Y, 1),
                ["width"] = Math.Round(rect.Width, 1),
                ["height"] = Math.Round(rect.Height, 1),
            });
        }
        return new JsonObject
        {
            ["ok"] = true,
            ["image"] = new JsonObject { ["media_type"] = "image/jpeg", ["data"] = jpeg },
            ["width"] = outWidth,
            ["height"] = outHeight,
            ["screen_bounds"] = new JsonObject
            {
                ["x"] = bounds.Left, ["y"] = bounds.Top,
                ["width"] = bounds.Width, ["height"] = bounds.Height,
            },
            ["scale"] = scale,
            ["excluded_rects"] = excludedJson,
        };
    }

    private readonly record struct OnScreenWindow(int Pid, byte Alpha, RectangleF Bounds);

    /// Subtracts opaque non-Atlas windows sitting above each Atlas window in Win32 top-to-bottom
    /// Z-order so foreground apps covering an unfocused Atlas window are not blacked out.
    /// Fails closed to the full `atlasRects` when `atlasPid` is absent or a rect cannot be matched.
    private static List<RectangleF> ExposedAtlasRects(List<RectangleF> atlasRects, int? atlasPid)
    {
        if (atlasRects.Count == 0) return [];
        if (atlasPid is null || atlasPid <= 0) return atlasRects;
        var windows = new List<OnScreenWindow>();
        AppWin32.EnumWindows((hwnd, _lParam) =>
        {
            if (!Win32.IsWindowVisible(hwnd) || Win32.IsIconic(hwnd) || AppWin32.Cloaked(hwnd) != 0)
                return true;
            var frame = Front.Frame(hwnd);
            if (frame is null) return true;
            var rect = RectangleF.FromLTRB(frame.Value.Left, frame.Value.Top, frame.Value.Right, frame.Value.Bottom);
            if (rect.Width < 1 || rect.Height < 1) return true;
            Win32.GetWindowThreadProcessId(hwnd, out var pid);
            byte alpha = 255;
            var exStyle = AppWin32.GetWindowLong(hwnd, ScreenNative.GWL_EXSTYLE);
            if ((exStyle & ScreenNative.WS_EX_LAYERED) != 0
                && ScreenNative.GetLayeredWindowAttributes(hwnd, out uint _, out var layeredAlpha, out var flags)
                && (flags & ScreenNative.LWA_ALPHA) != 0)
            {
                alpha = layeredAlpha;
            }
            windows.Add(new OnScreenWindow((int)pid, alpha, rect));
            return true;
        }, IntPtr.Zero);
        if (windows.Count == 0) return atlasRects;

        var result = new List<RectangleF>();
        foreach (var target in atlasRects)
        {
            var atlasIndex = windows.FindIndex(w => w.Pid == atlasPid.Value && RectsMatch(w.Bounds, target));
            if (atlasIndex < 0)
            {
                result.Add(target);
                continue;
            }
            if (windows[atlasIndex].Alpha <= 2) continue;
            var pieces = new List<RectangleF> { target };
            for (var i = 0; i < atlasIndex; i++)
            {
                var above = windows[i];
                if (above.Pid == atlasPid.Value || above.Alpha <= 230) continue;
                var next = new List<RectangleF>();
                foreach (var piece in pieces)
                    next.AddRange(SubtractRect(piece, above.Bounds));
                pieces = next;
                if (pieces.Count == 0) break;
            }
            result.AddRange(pieces);
        }
        return result;
    }

    private static bool RectsMatch(RectangleF a, RectangleF b) =>
        Math.Abs(a.Left - b.Left) <= 2f
        && Math.Abs(a.Top - b.Top) <= 2f
        && Math.Abs(a.Width - b.Width) <= 2f
        && Math.Abs(a.Height - b.Height) <= 2f;

    private static List<RectangleF> SubtractRect(RectangleF rect, RectangleF cut)
    {
        var hit = RectangleF.Intersect(rect, cut);
        if (hit.IsEmpty || hit.Width <= 0.5f || hit.Height <= 0.5f) return [rect];
        var remaining = new List<RectangleF>(4);
        if (hit.Top > rect.Top)
            remaining.Add(new RectangleF(rect.Left, rect.Top, rect.Width, hit.Top - rect.Top));
        if (hit.Bottom < rect.Bottom)
            remaining.Add(new RectangleF(rect.Left, hit.Bottom, rect.Width, rect.Bottom - hit.Bottom));
        if (hit.Left > rect.Left)
            remaining.Add(new RectangleF(rect.Left, hit.Top, hit.Left - rect.Left, hit.Height));
        if (hit.Right < rect.Right)
            remaining.Add(new RectangleF(hit.Right, hit.Top, rect.Right - hit.Right, hit.Height));
        return remaining.FindAll(r => r.Width > 0.5f && r.Height > 0.5f);
    }

    private static void RequireUnprivilegedForeground()
    {
        if (Front.OutranksUs()) throw new Refusal("elevated_window");
    }

    private static (int X, int Y) Normalized(double x, double y)
    {
        var vx = ScreenNative.GetSystemMetrics(ScreenNative.SM_XVIRTUALSCREEN);
        var vy = ScreenNative.GetSystemMetrics(ScreenNative.SM_YVIRTUALSCREEN);
        var vw = Math.Max(1, ScreenNative.GetSystemMetrics(ScreenNative.SM_CXVIRTUALSCREEN));
        var vh = Math.Max(1, ScreenNative.GetSystemMetrics(ScreenNative.SM_CYVIRTUALSCREEN));
        var nx = (int)Math.Round((x - vx) * 65535.0 / Math.Max(1, vw - 1));
        var ny = (int)Math.Round((y - vy) * 65535.0 / Math.Max(1, vh - 1));
        return (Math.Clamp(nx, 0, 65535), Math.Clamp(ny, 0, 65535));
    }

    private static void SendMouse(double x, double y, uint flags, uint mouseData = 0)
    {
        var (nx, ny) = Normalized(x, y);
        var input = new ScreenNative.INPUT
        {
            type = ScreenNative.INPUT_MOUSE,
            u = new ScreenNative.InputUnion
            {
                mi = new ScreenNative.MOUSEINPUT
                {
                    dx = nx,
                    dy = ny,
                    mouseData = mouseData,
                    dwFlags = flags | ScreenNative.MOUSEEVENTF_ABSOLUTE | ScreenNative.MOUSEEVENTF_VIRTUALDESK,
                    dwExtraInfo = SyntheticTag,
                },
            },
        };
        if (ScreenNative.SendInput(1, [input], Marshal.SizeOf<ScreenNative.INPUT>()) != 1)
            throw new Refusal("input_failed");
    }

    private static (uint Down, uint Up) ButtonFlags(string button) => button switch
    {
        "right" => (ScreenNative.MOUSEEVENTF_RIGHTDOWN, ScreenNative.MOUSEEVENTF_RIGHTUP),
        "middle" => (ScreenNative.MOUSEEVENTF_MIDDLEDOWN, ScreenNative.MOUSEEVENTF_MIDDLEUP),
        _ => (ScreenNative.MOUSEEVENTF_LEFTDOWN, ScreenNative.MOUSEEVENTF_LEFTUP),
    };

    private static JsonObject Click(double x, double y, string button, int clicks)
    {
        RequireUnprivilegedForeground();
        var (down, up) = ButtonFlags(button);
        SendMouse(x, y, ScreenNative.MOUSEEVENTF_MOVE);
        for (var i = 0; i < clicks; i++)
        {
            SendMouse(x, y, down);
            SendMouse(x, y, up);
        }
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static JsonObject Drag((double X, double Y) from, (double X, double Y) to, string button)
    {
        RequireUnprivilegedForeground();
        var (down, up) = ButtonFlags(button);
        SendMouse(from.X, from.Y, ScreenNative.MOUSEEVENTF_MOVE);
        SendMouse(from.X, from.Y, down);
        for (var step = 1; step <= DragSteps; step++)
        {
            var t = (double)step / DragSteps;
            SendMouse(from.X + (to.X - from.X) * t, from.Y + (to.Y - from.Y) * t, ScreenNative.MOUSEEVENTF_MOVE);
            Thread.Sleep(8);
        }
        SendMouse(to.X, to.Y, up);
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static JsonObject Move(double x, double y)
    {
        SendMouse(x, y, ScreenNative.MOUSEEVENTF_MOVE);
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static JsonObject Scroll(double x, double y, string direction, int amount)
    {
        SendMouse(x, y, ScreenNative.MOUSEEVENTF_MOVE);
        var delta = amount * 120;
        var (flag, signed) = direction switch
        {
            "up" => (ScreenNative.MOUSEEVENTF_WHEEL, delta),
            "down" => (ScreenNative.MOUSEEVENTF_WHEEL, -delta),
            "right" => (ScreenNative.MOUSEEVENTF_HWHEEL, delta),
            "left" => (ScreenNative.MOUSEEVENTF_HWHEEL, -delta),
            _ => throw new Refusal("bad_request"),
        };
        SendMouse(x, y, flag, unchecked((uint)signed));
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static ScreenNative.INPUT KeyInput(ushort vk, ushort scan, uint flags) => new()
    {
        type = ScreenNative.INPUT_KEYBOARD,
        u = new ScreenNative.InputUnion
        {
            ki = new ScreenNative.KEYBDINPUT
            {
                wVk = vk, wScan = scan, dwFlags = flags, dwExtraInfo = SyntheticTag,
            },
        },
    };

    private static JsonObject PressKey(KeyCombo combo)
    {
        RequireUnprivilegedForeground();
        if (Front.FocusIsPassword()) throw new Refusal("secure_input");
        var mods = new List<ushort>();
        if (combo.Ctrl) mods.Add(0x11);
        if (combo.Alt) mods.Add(0x12);
        if (combo.Shift) mods.Add(0x10);
        if (combo.Win) mods.Add(0x5B);
        var seq = new List<ScreenNative.INPUT>();
        foreach (var m in mods) seq.Add(KeyInput(m, 0, 0));
        var ext = combo.Extended ? ScreenNative.KEYEVENTF_EXTENDEDKEY : 0u;
        seq.Add(KeyInput((ushort)combo.VirtualKey, 0, ext));
        seq.Add(KeyInput((ushort)combo.VirtualKey, 0, ext | ScreenNative.KEYEVENTF_KEYUP));
        for (var i = mods.Count - 1; i >= 0; i--)
            seq.Add(KeyInput(mods[i], 0, ScreenNative.KEYEVENTF_KEYUP));
        var sent = ScreenNative.SendInput((uint)seq.Count, seq.ToArray(), Marshal.SizeOf<ScreenNative.INPUT>());
        if (sent != seq.Count) throw new Refusal("input_failed");
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static JsonObject TypeText(string text)
    {
        RequireUnprivilegedForeground();
        if (Front.FocusIsPassword()) throw new Refusal("secure_input");
        var seq = new List<ScreenNative.INPUT>(text.Length * 2);
        foreach (var ch in text)
        {
            seq.Add(KeyInput(0, ch, ScreenNative.KEYEVENTF_UNICODE));
            seq.Add(KeyInput(0, ch, ScreenNative.KEYEVENTF_UNICODE | ScreenNative.KEYEVENTF_KEYUP));
        }
        var sent = ScreenNative.SendInput((uint)seq.Count, seq.ToArray(), Marshal.SizeOf<ScreenNative.INPUT>());
        if (sent != seq.Count) throw new Refusal("input_failed");
        return new JsonObject { ["ok"] = true, ["via"] = "events" };
    }

    private static JsonObject HitTest(double x, double y)
    {
        var reply = new JsonObject { ["ok"] = true };
        try
        {
            var element = AutomationElement.FromPoint(new System.Windows.Point(x, y));
            if (element is null) return reply;
            var pid = element.Current.ProcessId;
            if (pid > 0)
            {
                reply["pid"] = pid;
                try
                {
                    using var proc = Process.GetProcessById(pid);
                    reply["app"] = Front.AppName(proc);
                    reply["bundle_id"] = proc.ProcessName + ".exe";
                }
                catch { }
            }
            var role = element.Current.ControlType?.ProgrammaticName;
            if (!string.IsNullOrEmpty(role)) reply["role"] = role.Replace("ControlType.", "");
            var (title, desc) = ResolveLabel(element);
            if (!string.IsNullOrEmpty(title)) reply["title"] = title;
            if (!string.IsNullOrEmpty(desc)) reply["description"] = desc;
        }
        catch { }
        return reply;
    }

    /// Reads Name/HelpText from the hit-tested UIA element, falling back to non-password
    /// ValuePattern text or up to two non-Window ancestors so icon children inside named buttons
    /// keep their parent button label.
    private static (string? Title, string? Description) ResolveLabel(AutomationElement element)
    {
        var title = string.IsNullOrWhiteSpace(element.Current.Name) ? null : element.Current.Name;
        var desc = string.IsNullOrWhiteSpace(element.Current.HelpText) ? null : element.Current.HelpText;
        if (title is null && desc is null && !element.Current.IsPassword
            && element.TryGetCurrentPattern(ValuePattern.Pattern, out var patternObj)
            && patternObj is ValuePattern vp)
        {
            var val = vp.Current.Value;
            if (!string.IsNullOrWhiteSpace(val))
                title = val.Length > 200 ? val[..200] : val;
        }
        var current = element;
        for (var hops = 0; title is null && desc is null && hops < 2; hops++)
        {
            var parent = TreeWalker.RawViewWalker.GetParent(current);
            if (parent is null || parent.Current.ControlType == ControlType.Window) break;
            if (!string.IsNullOrWhiteSpace(parent.Current.Name)) title = parent.Current.Name;
            if (!string.IsNullOrWhiteSpace(parent.Current.HelpText)) desc = parent.Current.HelpText;
            current = parent;
        }
        return (title, desc);
    }
}

internal static class ScreenInputWatch
{
    private static readonly object Gate = new();
    // Pinned: a hook's delegate must outlive the hook.
    private static readonly ScreenNative.LowLevelProc MouseProc = OnMouse;
    private static readonly ScreenNative.LowLevelProc KeyProc = OnKey;
    private static Thread? _thread;
    private static uint _threadId;

    public static JsonObject Turn(bool on)
    {
        lock (Gate)
        {
            if (!on)
            {
                if (_thread is { } active)
                {
                    ScreenNative.PostThreadMessage(_threadId, ScreenNative.WM_QUIT, IntPtr.Zero, IntPtr.Zero);
                    active.Join();
                    _thread = null;
                    _threadId = 0;
                }
                return new JsonObject { ["ok"] = true };
            }
            if (_thread is not null) return new JsonObject { ["ok"] = true };
            return Start();
        }
    }

    private static JsonObject Start()
    {
        using var ready = new ManualResetEventSlim();
        var armed = false;
        var thread = new Thread(() =>
        {
            var mouseHook = IntPtr.Zero;
            var keyHook = IntPtr.Zero;
            try
            {
                try
                {
                    _threadId = ScreenNative.GetCurrentThreadId();
                    // Force Win32 message queue creation before releasing Start() so an immediate
                    // Turn(false) PostThreadMessage(WM_QUIT) is never dropped before GetMessage.
                    ScreenNative.PeekMessage(out _, IntPtr.Zero, 0, 0, ScreenNative.PM_NOREMOVE);
                    var module = ScreenNative.GetModuleHandle(null);
                    mouseHook = ScreenNative.SetWindowsHookEx(ScreenNative.WH_MOUSE_LL, MouseProc, module, 0);
                    keyHook = ScreenNative.SetWindowsHookEx(ScreenNative.WH_KEYBOARD_LL, KeyProc, module, 0);
                    armed = mouseHook != IntPtr.Zero && keyHook != IntPtr.Zero;
                }
                finally
                {
                    ready.Set();
                }
                if (!armed) return;
                while (ScreenNative.GetMessage(out var msg, IntPtr.Zero, 0, 0) > 0)
                {
                    ScreenNative.TranslateMessage(ref msg);
                    ScreenNative.DispatchMessage(ref msg);
                }
            }
            finally
            {
                if (mouseHook != IntPtr.Zero) ScreenNative.UnhookWindowsHookEx(mouseHook);
                if (keyHook != IntPtr.Zero) ScreenNative.UnhookWindowsHookEx(keyHook);
            }
        }) { IsBackground = true, Name = "screen input watch" };
        _thread = thread;
        thread.Start();
        ready.Wait();
        if (!armed)
        {
            thread.Join();
            _thread = null;
            _threadId = 0;
            return new JsonObject { ["ok"] = false, ["error"] = "tap_refused" };
        }
        return new JsonObject { ["ok"] = true };
    }

    private const int WmMouseMove = 0x0200;
    private const int WmLButtonDown = 0x0201;
    private const int WmRButtonDown = 0x0204;
    private const int WmMButtonDown = 0x0207;
    private const int WmXButtonDown = 0x020B;

    private static IntPtr OnMouse(int code, IntPtr wParam, IntPtr lParam)
    {
        if (code >= 0)
        {
            var msg = wParam.ToInt32();
            var kind = msg == WmMouseMove
                ? "move"
                : (msg == WmLButtonDown || msg == WmRButtonDown || msg == WmMButtonDown || msg == WmXButtonDown)
                    ? "click"
                    : null;
            if (kind is not null)
            {
                var info = Marshal.PtrToStructure<ScreenNative.MSLLHOOKSTRUCT>(lParam);
                var synthetic = info.dwExtraInfo == ScreenCommands.SyntheticTag;
                Output.Line(new JsonObject
                {
                    ["event"] = "screen.input",
                    ["kind"] = kind,
                    ["x"] = info.pt.X,
                    ["y"] = info.pt.Y,
                    ["synthetic"] = synthetic,
                });
            }
        }
        return ScreenNative.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
    }

    private static IntPtr OnKey(int code, IntPtr wParam, IntPtr lParam)
    {
        if (code >= 0 && (wParam == (IntPtr)0x0100 || wParam == (IntPtr)0x0104))
        {
            var info = Marshal.PtrToStructure<ScreenNative.KBDLLHOOKSTRUCT>(lParam);
            var synthetic = info.dwExtraInfo == ScreenCommands.SyntheticTag;
            Output.Line(new JsonObject
            {
                ["event"] = "screen.input",
                ["kind"] = "key",
                ["synthetic"] = synthetic,
            });
        }
        return ScreenNative.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
    }
}

internal static class ScreenNative
{
    public const int INPUT_MOUSE = 0;
    public const int INPUT_KEYBOARD = 1;
    public const uint MOUSEEVENTF_MOVE = 0x0001;
    public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
    public const uint MOUSEEVENTF_LEFTUP = 0x0004;
    public const uint MOUSEEVENTF_RIGHTDOWN = 0x0008;
    public const uint MOUSEEVENTF_RIGHTUP = 0x0010;
    public const uint MOUSEEVENTF_MIDDLEDOWN = 0x0020;
    public const uint MOUSEEVENTF_MIDDLEUP = 0x0040;
    public const uint MOUSEEVENTF_WHEEL = 0x0800;
    public const uint MOUSEEVENTF_HWHEEL = 0x1000;
    public const uint MOUSEEVENTF_VIRTUALDESK = 0x4000;
    public const uint MOUSEEVENTF_ABSOLUTE = 0x8000;
    public const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    public const uint KEYEVENTF_KEYUP = 0x0002;
    public const uint KEYEVENTF_UNICODE = 0x0004;
    public const int SM_XVIRTUALSCREEN = 76;
    public const int SM_YVIRTUALSCREEN = 77;
    public const int SM_CXVIRTUALSCREEN = 78;
    public const int SM_CYVIRTUALSCREEN = 79;
    public const int WH_KEYBOARD_LL = 13;
    public const int WH_MOUSE_LL = 14;
    public const uint WM_QUIT = 0x0012;
    public const uint PM_NOREMOVE = 0x0000;
    public const int GWL_EXSTYLE = -20;
    public const int WS_EX_LAYERED = 0x00080000;
    public const uint LWA_ALPHA = 0x00000002;

    public delegate IntPtr LowLevelProc(int nCode, IntPtr wParam, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    public struct POINT { public int X; public int Y; }

    [StructLayout(LayoutKind.Sequential)]
    public struct MSLLHOOKSTRUCT { public POINT pt; public uint mouseData; public uint flags; public uint time; public UIntPtr dwExtraInfo; }

    [StructLayout(LayoutKind.Sequential)]
    public struct KBDLLHOOKSTRUCT { public uint vkCode; public uint scanCode; public uint flags; public uint time; public UIntPtr dwExtraInfo; }

    [StructLayout(LayoutKind.Sequential)]
    public struct MOUSEINPUT { public int dx; public int dy; public uint mouseData; public uint dwFlags; public uint time; public UIntPtr dwExtraInfo; }

    [StructLayout(LayoutKind.Sequential)]
    public struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public UIntPtr dwExtraInfo; }

    [StructLayout(LayoutKind.Explicit)]
    public struct InputUnion { [FieldOffset(0)] public MOUSEINPUT mi; [FieldOffset(0)] public KEYBDINPUT ki; }

    [StructLayout(LayoutKind.Sequential)]
    public struct INPUT { public int type; public InputUnion u; }

    [StructLayout(LayoutKind.Sequential)]
    public struct MSG { public IntPtr hwnd; public uint message; public IntPtr wParam; public IntPtr lParam; public uint time; public POINT pt; }

    [DllImport("user32.dll")] public static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int nIndex);
    [DllImport("user32.dll")] public static extern IntPtr SetWindowsHookEx(int idHook, LowLevelProc lpfn, IntPtr hMod, uint dwThreadId);
    [DllImport("user32.dll")] public static extern bool UnhookWindowsHookEx(IntPtr hhk);
    [DllImport("user32.dll")] public static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool PeekMessage(out MSG lpMsg, IntPtr hWnd, uint wMsgFilterMin, uint wMsgFilterMax, uint wRemoveMsg);
    [DllImport("user32.dll")] public static extern int GetMessage(out MSG lpMsg, IntPtr hWnd, uint wMsgFilterMin, uint wMsgFilterMax);
    [DllImport("user32.dll")] public static extern bool TranslateMessage(ref MSG lpMsg);
    [DllImport("user32.dll")] public static extern IntPtr DispatchMessage(ref MSG lpMsg);
    [DllImport("user32.dll")] public static extern bool PostThreadMessage(uint idThread, uint msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool GetLayeredWindowAttributes(IntPtr hwnd, out uint crKey, out byte bAlpha, out uint dwFlags);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr GetModuleHandle(string? lpModuleName);
}
