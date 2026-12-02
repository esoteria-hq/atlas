// Native multiline EDIT scroll bars keep their own units, without the UIA provider's focus step.
using System.Runtime.InteropServices;
using System.Windows.Automation;

internal static class AppEditScroll
{
    private const int MultilineStyle = 0x4;
    private const uint TimeoutMs = 500;
    private const int ThumbPosition = 4;

    public static bool Available(int pid, AutomationElement field, AppScrollDirection direction)
    {
        if (AppEdit.Handle(pid, field) is not { } handle
            || (AppWin32.GetWindowLong(handle, AppWin32.GWL_STYLE) & MultilineStyle) == 0) return false;
        var bar = direction is AppScrollDirection.Up or AppScrollDirection.Down ? 1 : 0;
        return TryRead(handle, bar) is { } info && info.Page > 0
            && (long)info.Max - info.Min + 1 > info.Page;
    }

    public static void Scroll(int pid, AutomationElement field, AppScrollDirection direction, int amount)
    {
        var handle = AppEdit.Handle(pid, field) ?? throw new Refusal("input_failed");
        if (!field.Current.IsEnabled || !AppWin32.IsWindowEnabled(handle)
            || (AppWin32.GetWindowLong(handle, AppWin32.GWL_STYLE) & MultilineStyle) == 0)
            throw new Refusal("input_failed");
        var vertical = direction is AppScrollDirection.Up or AppScrollDirection.Down;
        var bar = vertical ? 1 : 0;
        var before = Read(handle, bar);
        var maximum = Math.Max(before.Min, (long)before.Max - Math.Max(0, (long)before.Page - 1));
        var step = Math.Max(1, (long)Math.Ceiling(before.Page * 0.1 * amount));
        var forward = direction is AppScrollDirection.Down or AppScrollDirection.Right;
        var wanted = Math.Clamp(before.Position + (forward ? step : -step), before.Min, maximum);
        // WM_*SCROLL carries a 16-bit absolute thumb position; never truncate a larger one.
        if (wanted < 0 || wanted > ushort.MaxValue) throw new Refusal("input_failed");
        if (wanted == before.Position) return;
        if (AppEdit.Handle(pid, field) != handle) throw new Refusal("element_not_found");
        var message = vertical ? 0x0115u : 0x0114u;
        if (AppWin32.SendMessageTimeout(handle, message, AppWin32.Pack(ThumbPosition, (int)wanted), 0,
            AppWin32.SMTO_ABORTIFHUNG, TimeoutMs, out _) == IntPtr.Zero)
            throw new Refusal("not_confirmed");
        if (AppEdit.Handle(pid, field) != handle || Read(handle, bar).Position != wanted)
            throw new Refusal("not_confirmed");
    }

    private static Info Read(IntPtr handle, int bar) =>
        TryRead(handle, bar) is { Page: > 0 } info ? info : throw new Refusal("input_failed");

    private static Info? TryRead(IntPtr handle, int bar)
    {
        var info = new Info { Size = (uint)Marshal.SizeOf<Info>(), Mask = 0x7 };
        return GetScrollInfo(handle, bar, ref info) ? info : null;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Info
    {
        public uint Size, Mask;
        public int Min, Max;
        public uint Page;
        public int Position, TrackPosition;
    }

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetScrollInfo(IntPtr window, int bar, ref Info info);
}
