// The Start menu's name for a Store app: what the user knows it by ("Notepad"), where its
// executable's description may be its file name ("Notepad.exe").
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

internal static class StartMenu
{
    private const uint SIGDN_NORMALDISPLAY = 0;
    private static readonly TimeSpan LookupTimeout = TimeSpan.FromSeconds(1.5);
    private static readonly ConcurrentDictionary<string, string> Names = new();

    /// A Store app's AppUserModelID, the id of its Start menu entry; null for a desktop app.
    public static string? AppId(Process app)
    {
        var handle = Win32.OpenProcess(Win32.PROCESS_QUERY_LIMITED_INFORMATION, false, (uint)app.Id);
        if (handle == IntPtr.Zero) return null;
        try
        {
            uint length = 256;
            var id = new StringBuilder((int)length);
            return AppWin32.GetApplicationUserModelId(handle, ref length, id) == 0 ? id.ToString() : null;
        }
        finally { Win32.CloseHandle(handle); }
    }

    /// The name its Start menu entry shows when `app` is a Store app that has one; null otherwise.
    public static string? NameOf(Process app)
    {
        if (AppId(app) is not { } id) return null;
        if (Names.TryGetValue(id, out var known)) return known;
        var lookup = Task.Run(() => ShellName(id));
        if (!lookup.Wait(LookupTimeout) || lookup.Result is not { } name) return null;
        Names[id] = name;
        return name;
    }

    private static string? ShellName(string id)
    {
        try
        {
            var shellItem = typeof(IShellItem).GUID;
            if (SHCreateItemFromParsingName(@"shell:AppsFolder\" + id, IntPtr.Zero, ref shellItem, out var item) != 0)
                return null;
            try
            {
                item.GetDisplayName(SIGDN_NORMALDISPLAY, out var name);
                return string.IsNullOrWhiteSpace(name) ? null : name.Trim();
            }
            finally { Marshal.ReleaseComObject(item); }
        }
        catch (COMException) { return null; }
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern int SHCreateItemFromParsingName(
        string path, IntPtr bindContext, ref Guid riid, [MarshalAs(UnmanagedType.Interface)] out IShellItem item);

    [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IShellItem
    {
        void BindToHandler(IntPtr bindContext, ref Guid handler, ref Guid riid, out IntPtr result);
        void GetParent(out IShellItem parent);
        void GetDisplayName(uint form, [MarshalAs(UnmanagedType.LPWStr)] out string name);
        void GetAttributes(uint mask, out uint attributes);
        void Compare(IShellItem other, uint hint, out int order);
    }
}
