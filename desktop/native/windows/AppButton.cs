// Native push-button notifications avoid accessibility providers that focus the app on Invoke.
using System.Windows.Automation;

internal static class AppButton
{
    private const uint Command = 0x0111;

    /// `deadline` is an `Environment.TickCount64`: a request's repeated presses share one wait.
    public static bool Invoke(int pid, AutomationElement element, long deadline)
    {
        if (element.Current.ControlType != ControlType.Button) return false;
        var handle = new IntPtr(element.Current.NativeWindowHandle);
        if (handle == IntPtr.Zero) return false;
        var kind = AppWin32.ClassOf(handle);
        if (!kind.Equals("Button", StringComparison.OrdinalIgnoreCase)
            && !kind.Contains(".BUTTON.", StringComparison.OrdinalIgnoreCase)) return false;
        if (!element.Current.IsEnabled || !AppWin32.IsWindowEnabled(handle))
            throw new Refusal("input_failed");
        var parent = AppWin32.GetParent(handle);
        Win32.GetWindowThreadProcessId(handle, out var owner);
        Win32.GetWindowThreadProcessId(parent, out var parentOwner);
        if (owner != (uint)pid || parentOwner != (uint)pid || !AppWin32.IsWindow(handle)
            || !AppWin32.IsWindow(parent)) throw new Refusal("element_not_found");
        var id = AppWin32.GetDlgCtrlID(handle);
        var left = (uint)Math.Max(1, deadline - Environment.TickCount64);
        // BN_CLICKED is zero in WM_COMMAND's high word; lParam identifies the child control.
        if (AppWin32.SendMessageTimeout(parent, Command, AppWin32.Pack(id, 0), handle,
            AppWin32.SMTO_ABORTIFHUNG, left, out _) == IntPtr.Zero)
            throw new Refusal("not_confirmed");
        return true;
    }
}
