// The Win32 calls the app-* commands use: every app's top-level windows, messages posted to one
// window (never the system input queue),
// DPI conversion for those messages, and opening an app without activating it.
using System.Runtime.InteropServices;
using System.Text;

internal static class AppWin32
{
    public const uint GW_OWNER = 4;
    public const int GWL_STYLE = -16;
    public const int GWL_EXSTYLE = -20;
    public const int WS_EX_TOOLWINDOW = 0x00000080;
    public const int WS_EX_APPWINDOW = 0x00040000;
    public const int DWMWA_CLOAKED = 14;
    public const int DWM_CLOAKED_SHELL = 0x2;

    public const uint WM_KEYDOWN = 0x0100;
    public const uint WM_KEYUP = 0x0101;
    public const uint WM_CHAR = 0x0102;
    public const uint WM_SYSKEYDOWN = 0x0104;
    public const uint WM_SYSKEYUP = 0x0105;
    public const uint WM_MOUSEMOVE = 0x0200;
    public const uint WM_LBUTTONDOWN = 0x0201;
    public const uint WM_LBUTTONUP = 0x0202;
    public const uint WM_LBUTTONDBLCLK = 0x0203;
    public const uint WM_RBUTTONDOWN = 0x0204;
    public const uint WM_RBUTTONUP = 0x0205;
    public const uint WM_RBUTTONDBLCLK = 0x0206;
    public const uint WM_MBUTTONDOWN = 0x0207;
    public const uint WM_MBUTTONUP = 0x0208;
    public const uint WM_MBUTTONDBLCLK = 0x0209;
    public const uint WM_MOUSEWHEEL = 0x020A;
    public const uint WM_MOUSEHWHEEL = 0x020E;
    public const int MK_LBUTTON = 0x0001;
    public const int MK_RBUTTON = 0x0002;
    public const int MK_MBUTTON = 0x0010;
    public const int WHEEL_DELTA = 120;

    public const uint WM_SETTEXT = 0x000C;
    public const uint EM_REPLACESEL = 0x00C2;
    public const uint EM_GETSEL = 0x00B0;
    public const uint EM_SETSEL = 0x00B1;
    public const uint SMTO_NORMAL = 0x0000;
    public const uint SMTO_ABORTIFHUNG = 0x0002;
    public const uint CWP_SKIPINVISIBLE = 0x0001;
    public const uint CWP_SKIPTRANSPARENT = 0x0004;
    public const uint MAPVK_VK_TO_VSC = 0;
    public const int VK_SHIFT = 0x10;

    public const uint SEE_MASK_NOCLOSEPROCESS = 0x00000040;
    public const uint SEE_MASK_NOASYNC = 0x00000100;
    public const uint SEE_MASK_FLAG_NO_UI = 0x00000400;
    public const int SW_SHOWNOACTIVATE = 4;

    [StructLayout(LayoutKind.Sequential)]
    public struct GUITHREADINFO
    {
        public int cbSize;
        public uint flags;
        public IntPtr hwndActive;
        public IntPtr hwndFocus;
        public IntPtr hwndCapture;
        public IntPtr hwndMenuOwner;
        public IntPtr hwndMoveSize;
        public IntPtr hwndCaret;
        public Win32.RECT rcCaret;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct SHELLEXECUTEINFO
    {
        public int cbSize;
        public uint fMask;
        public IntPtr hwnd;
        public string? lpVerb;
        public string lpFile;
        public string? lpParameters;
        public string? lpDirectory;
        public int nShow;
        public IntPtr hInstApp;
        public IntPtr lpIDList;
        public string? lpClass;
        public IntPtr hkeyClass;
        public uint dwHotKey;
        public IntPtr hIconOrMonitor;
        public IntPtr hProcess;
    }

    [DllImport("user32.dll")]
    public static extern bool EnumWindows(Win32.EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    public static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);

    [DllImport("user32.dll")]
    public static extern IntPtr GetParent(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern int GetDlgCtrlID(IntPtr hWnd);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool IsWindowEnabled(IntPtr hWnd);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")]
    public static extern int GetWindowLong(IntPtr hWnd, int nIndex);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll")]
    public static extern bool IsWindow(IntPtr hWnd);

    [DllImport("dwmapi.dll", EntryPoint = "DwmGetWindowAttribute")]
    public static extern int DwmGetWindowAttributeInt(IntPtr hwnd, int dwAttribute, out int pvAttribute, int cbAttribute);

    [DllImport("user32.dll")]
    public static extern bool GetGUIThreadInfo(uint idThread, ref GUITHREADINFO pgui);

    [DllImport("user32.dll", SetLastError = true, EntryPoint = "PostMessageW")]
    public static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW")]
    public static extern IntPtr SendMessageTimeout(
        IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam, uint fuFlags, uint uTimeout, out IntPtr lpdwResult);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    public static extern IntPtr SendTextTimeout(
        IntPtr hWnd, uint msg, IntPtr wParam, string text, uint flags, uint timeout, out IntPtr result);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
    public static extern IntPtr ReadTextTimeout(
        IntPtr hWnd, uint msg, IntPtr capacity, [Out] StringBuilder text, uint flags, uint timeout, out IntPtr result);

    [DllImport("user32.dll")]
    public static extern bool ScreenToClient(IntPtr hWnd, ref Win32.POINT lpPoint);

    [DllImport("user32.dll")]
    public static extern IntPtr ChildWindowFromPointEx(IntPtr hwndParent, Win32.POINT pt, uint uFlags);

    [DllImport("user32.dll")]
    public static extern IntPtr GetWindowDpiAwarenessContext(IntPtr hwnd);

    [DllImport("user32.dll")]
    public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr dpiContext);

    [DllImport("user32.dll")]
    public static extern bool PhysicalToLogicalPointForPerMonitorDPI(IntPtr hWnd, ref Win32.POINT lpPoint);

    [DllImport("user32.dll", EntryPoint = "MapVirtualKeyW")]
    public static extern uint MapVirtualKey(uint uCode, uint uMapType);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "VkKeyScanExW")]
    public static extern short VkKeyScanEx(char ch, IntPtr dwhkl);

    [DllImport("user32.dll")]
    public static extern IntPtr GetKeyboardLayout(uint idThread);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int ToUnicodeEx(
        uint wVirtKey, uint wScanCode, byte[] lpKeyState, StringBuilder pwszBuff, int cchBuff, uint wFlags, IntPtr dwhkl);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "ShellExecuteExW")]
    public static extern bool ShellExecuteEx(ref SHELLEXECUTEINFO lpExecInfo);

    public const uint LSFW_LOCK = 1;
    public const uint LSFW_UNLOCK = 2;

    [DllImport("user32.dll")]
    public static extern bool LockSetForegroundWindow(uint uLockCode);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, EntryPoint = "SearchPathW")]
    public static extern uint SearchPath(
        string? lpPath, string lpFileName, string? lpExtension, int nBufferLength, StringBuilder lpBuffer, IntPtr lpFilePart);

    [DllImport("kernel32.dll")]
    public static extern int GetProcessId(IntPtr process);

    /// Its start and, once it has exited, its exit, as file times.
    [DllImport("kernel32.dll")]
    public static extern bool GetProcessTimes(IntPtr process, out long creation, out long exit, out long kernel, out long user);

    public const uint WAIT_OBJECT_0 = 0;

    [DllImport("kernel32.dll")]
    public static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetApplicationUserModelId(IntPtr hProcess, ref uint applicationUserModelIdLength, StringBuilder? applicationUserModelId);

    public static string ClassOf(IntPtr window)
    {
        var name = new StringBuilder(256);
        return GetClassName(window, name, name.Capacity) > 0 ? name.ToString() : "";
    }

    /// The window is hidden by the shell or its app (another virtual desktop, a suspended Store app).
    public static int Cloaked(IntPtr window) =>
        DwmGetWindowAttributeInt(window, DWMWA_CLOAKED, out var cloaked, sizeof(int)) == 0 ? cloaked : 0;

    /// An app that doesn't answer in time may still act on the message, as a Button opening a dialog does.
    public static long Ask(IntPtr window, uint message, IntPtr wParam, IntPtr lParam, Deadline deadline) =>
        SendMessageTimeout(window, message, wParam, lParam, SMTO_ABORTIFHUNG, deadline.LeftOrFail(), out var result) != IntPtr.Zero
            ? (long)result
            : throw new Refusal("automation_failed");

    /// Two 16-bit halves packed the way window messages carry a point or a wheel delta.
    public static IntPtr Pack(int low, int high) => (IntPtr)unchecked((int)(((uint)high << 16) | ((uint)low & 0xFFFF)));
}

/// One app-* request's time for its waits on the app, as desktop/native/contract.md sets it.
internal sealed class Deadline(long at)
{
    private const int RequestMs = 3_000;
    private const int LateRefusalMs = 250;

    /// Guards what the helper keeps for each app between requests: its latest snapshot and the
    /// field its last click, press or app-type used. A worker the helper stopped waiting for can
    /// write it while a request to another app reads it.
    public static readonly Lock Memory = new();

    private bool abandoned;

    public static Deadline Start() => new(Environment.TickCount64 + RequestMs);

    public long At => at;

    public long Remaining => at - Environment.TickCount64;

    public TimeSpan WorkerWait => TimeSpan.FromMilliseconds(Math.Max(0, Remaining) + LateRefusalMs);

    public uint LeftOrFail() => Remaining is > 0 and var left ? (uint)left : throw new Refusal("automation_failed");

    public void BeforeActing() => LeftOrFail();

    /// The helper answered `automation_failed` without waiting for the request's worker.
    public void Abandon()
    {
        lock (Memory) abandoned = true;
    }

    /// The check and the write are one step, so a worker the helper has answered for keeps nothing.
    public void Keep(Action write)
    {
        lock (Memory)
        {
            if (abandoned) throw new Refusal("automation_failed");
            BeforeActing();
            write();
        }
    }
}
