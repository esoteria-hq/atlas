// Native push-button notifications avoid accessibility providers that focus the app on Invoke.
using System.Windows.Automation;

internal static class AppButton
{
    private const uint Command = 0x0111;

    public static bool Invoke(int pid, AutomationElement element, Deadline deadline)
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
        // BN_CLICKED is zero in WM_COMMAND's high word; lParam identifies the child control.
        AppWin32.Ask(parent, Command, AppWin32.Pack(AppWin32.GetDlgCtrlID(handle), 0), handle, deadline);
        return true;
    }
}
