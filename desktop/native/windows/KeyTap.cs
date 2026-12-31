// Global keyboard/mouse hooks consume configured triggers and stream voice gestures and other clicks.
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

/// One key held: down, at most one taint, then up (clean unless tainted).
internal sealed class HeldKey(string name)
{
    private bool down;
    private bool tainted;

    public bool IsDown => down;

    public void Begin()
    {
        down = true;
        tainted = false;
        Output.Line(new JsonObject { ["event"] = $"{name}.down", ["at_ns"] = Clock.NowNs() });
    }

    public void Taint()
    {
        if (!down || tainted) return;
        tainted = true;
        Output.Line(new JsonObject { ["event"] = $"{name}.taint" });
    }

    public void End(bool clean)
    {
        if (!down) return;
        down = false;
        Output.Line(new JsonObject { ["event"] = $"{name}.up", ["clean"] = clean && !tainted, ["at_ns"] = Clock.NowNs() });
        tainted = false;
    }
}

internal static class KeyTap
{
    private static readonly object Gate = new();
    private static Thread? thread;
    private static bool? armed;
    private static Chord compose = Chord.AltShiftSpace;
    private static Chord? dictateChord;
    private static int modifiers;
    private static readonly (int Vk, int Bit)[] ModifierKeys =
    [
        (Win32.VK_LCONTROL, 1), (Win32.VK_RCONTROL, 2),
        (Win32.VK_LMENU, 4), (Win32.VK_RMENU, 8),
        (Win32.VK_LSHIFT, 16), (Win32.VK_RSHIFT, 32),
        (Win32.VK_LWIN, 64), (Win32.VK_RWIN, 128),
    ];
    private static bool suspended;
    private static readonly HashSet<(uint, bool)> swallowedKeys = new();
    private static readonly HashSet<int> swallowedButtons = new();
    private static readonly HeldKey ComposeHeld = new("compose");
    private static readonly HeldKey DictateHeld = new("dictate");
    // Pinned: a hook's delegate must outlive the hook.
    private static Win32.HookProc? keyboardProc;
    private static Win32.HookProc? mouseProc;

    /// Arms the hooks once; a later `keys` only re-binds the chords (a key held now that
    /// that changed ends unclean).
    public static JsonObject Arm(Chord composeChord, Chord? dictate)
    {
        lock (Gate)
        {
            if (composeChord != compose) ComposeHeld.End(false);
            if (dictate != dictateChord) DictateHeld.End(false);
            compose = composeChord;
            dictateChord = dictate;
            if (armed is null) Start();
            return armed == true
                ? new JsonObject { ["ok"] = true }
                : new JsonObject { ["ok"] = false, ["error"] = "tap_refused" };
        }
    }

    private static void Start()
    {
        using var ready = new ManualResetEventSlim();
        thread = new Thread(() =>
        {
            keyboardProc = OnKey;
            mouseProc = OnMouse;
            var module = Win32.GetModuleHandle(null);
            var keyboard = Win32.SetWindowsHookEx(Win32.WH_KEYBOARD_LL, keyboardProc, module, 0);
            var mouse = Win32.SetWindowsHookEx(Win32.WH_MOUSE_LL, mouseProc, module, 0);
            armed = keyboard != IntPtr.Zero && mouse != IntPtr.Zero;
            ready.Set();
            if (armed != true) return;
            while (Win32.GetMessage(out var message, IntPtr.Zero, 0, 0) > 0)
            {
                Win32.TranslateMessage(ref message);
                Win32.DispatchMessage(ref message);
            }
            Win32.UnhookWindowsHookEx(keyboard);
            Win32.UnhookWindowsHookEx(mouse);
        }) { IsBackground = true, Name = "key tap" };
        thread.Start();
        ready.Wait();
    }

    public static JsonObject Suspend(bool on)
    {
        lock (Gate) { suspended = on; ComposeHeld.End(false); DictateHeld.End(false); }
        return new JsonObject { ["ok"] = true };
    }

    private static IntPtr OnKey(int code, IntPtr wParam, IntPtr lParam)
    {
        if (code < 0) return Win32.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
        var info = Marshal.PtrToStructure<Win32.KBDLLHOOKSTRUCT>(lParam);
        int message = (int)wParam;
        bool down = message is Win32.WM_KEYDOWN or Win32.WM_SYSKEYDOWN;
        bool up = message is Win32.WM_KEYUP or Win32.WM_SYSKEYUP;
        lock (Gate)
        {
            int bit = Chord.ModifierBit((int)info.vkCode, info.scanCode, info.flags);
            ReconcileModifiers(bit);
            if (ApplyKey(info, bit, down, up)) return (IntPtr)1;
        }
        return Win32.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
    }

    internal static bool ApplyKey(Win32.KBDLLHOOKSTRUCT info, int bit, bool down, bool up)
    {
        if (down) modifiers |= bit;
        else if (up) modifiers &= ~bit;
        var physical = (info.scanCode, (info.flags & 1) != 0);
        bool consumed = up && swallowedKeys.Remove(physical);
        if (!suspended)
        {
            bool composeTaken = Follow(ComposeHeld, compose, info, bit, down, up);
            bool dictateTaken = dictateChord is { } chord && Follow(DictateHeld, chord, info, bit, down, up);
            if (dictateChord is null) RightControl(bit, down, up);
            if (down && (composeTaken || dictateTaken || swallowedKeys.Contains(physical)))
            { swallowedKeys.Add(physical); consumed = true; }
        }
        return consumed;
    }

    private static void RightControl(int bit, bool down, bool up)
    {
        if (bit == 2)
        {
            if (down && !DictateHeld.IsDown) { DictateHeld.Begin(); if (modifiers != 2) DictateHeld.Taint(); }
            else if (up) DictateHeld.End(true);
        }
        else if (down) DictateHeld.Taint();
    }

    private static bool Follow(HeldKey held, Chord chord, Win32.KBDLLHOOKSTRUCT key, int bit, bool down, bool up)
    {
        if (bit != 0)
        {
            if (held.IsDown)
            {
                if (!chord.RequiredHeld(modifiers)) held.End(true);
                else if (!chord.ModifiersHeld(modifiers)) held.Taint();
            }
            else if (down && chord.Kind == Trigger.Modifiers && chord.ModifiersHeld(modifiers)) held.Begin();
            return false;
        }
        if (chord.KeyMatches(key))
        {
            if (down && !held.IsDown && chord.ModifiersHeld(modifiers)) held.Begin();
            bool taken = held.IsDown;
            if (up) held.End(true);
            return taken;
        }
        if (down) held.Taint();
        return false;
    }

    private static bool Mouse(HeldKey held, Chord chord, int button, bool down)
    {
        if (chord.Kind != Trigger.Mouse || chord.Code != button) { if (down) held.Taint(); return false; }
        if (down && !held.IsDown && chord.ModifiersHeld(modifiers)) held.Begin();
        bool consumed = held.IsDown;
        if (!down) held.End(true);
        return consumed;
    }

    /// Clears modifier bits whose physical key is no longer held (e.g. key-up lost across Win+L,
    /// UAC or Ctrl+Alt+Del); skips `excludeBit`, whose async key state may lag the arriving LL event.
    private static void ReconcileModifiers(int excludeBit)
    {
        foreach (var (vk, bit) in ModifierKeys)
        {
            if (bit == excludeBit || (modifiers & bit) == 0) continue;
            if ((Win32.GetAsyncKeyState(vk) & 0x8000) == 0) modifiers &= ~bit;
        }
    }

    private static IntPtr OnMouse(int code, IntPtr wParam, IntPtr lParam)
    {
        int message = (int)wParam;
        bool down = message is Win32.WM_LBUTTONDOWN or Win32.WM_RBUTTONDOWN or Win32.WM_MBUTTONDOWN or Win32.WM_XBUTTONDOWN;
        bool up = message is 0x208 or 0x20C;
        if (code >= 0 && (down || up))
        {
            var info = Marshal.PtrToStructure<Win32.MSLLHOOKSTRUCT>(lParam);
            int button = message is Win32.WM_MBUTTONDOWN or 0x208 ? 2
                : message is Win32.WM_XBUTTONDOWN or 0x20C ? 2 + (int)(info.mouseData >> 16) : -1;
            lock (Gate)
            {
                ReconcileModifiers(0);
                if (ApplyMouse(button, down, up)) return (IntPtr)1;
                if (down) Output.Line(new JsonObject { ["event"] = "click", ["x"] = info.pt.x, ["y"] = info.pt.y });
            }
        }
        return Win32.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
    }

    internal static bool ApplyMouse(int button, bool down, bool up)
    {
        bool consumed = up && swallowedButtons.Remove(button);
        if (!suspended)
        {
            bool composeTaken = Mouse(ComposeHeld, compose, button, down);
            bool dictateTaken = dictateChord is { } chord && Mouse(DictateHeld, chord, button, down);
            if (dictateChord is null && down) DictateHeld.Taint();
            if (down && (composeTaken || dictateTaken)) { swallowedButtons.Add(button); consumed = true; }
        }
        return consumed;
    }
}
