// Read a foreground browser's address bar for microphone-backed call detection, from old Atlas.
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows.Automation;

internal static class BrowserRoom
{
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    private static readonly string[] Browsers = { "chrome", "msedge", "firefox", "brave", "opera", "vivaldi" };
    private static readonly string[] Names = {
        "Address and search bar", "Search or enter web address", "Search with Google or enter address",
        "Search or enter address", "Address field", "Address bar", "Search or enter an address"
    };
    public static string Read()
    {
        try
        {
            var window = GetForegroundWindow();
            GetWindowThreadProcessId(window, out var pid);
            using var process = Process.GetProcessById((int)pid);
            if (!Browsers.Contains(process.ProcessName, StringComparer.OrdinalIgnoreCase)) return "";
            var root = AutomationElement.FromHandle(window);
            Condition names = new OrCondition(Names.Select(n => (Condition)new PropertyCondition(AutomationElement.NameProperty, n)).ToArray());
            var bar = root.FindFirst(TreeScope.Descendants, new AndCondition(
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit), names));
            bar ??= root.FindFirst(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit));
            if (bar is null || !bar.TryGetCurrentPattern(ValuePattern.Pattern, out var pattern) || pattern is not ValuePattern value) return "";
            var raw = (value.Current.Value ?? "").Trim();
            if (!raw.Contains("://") && raw.Contains('.') && !raw.Contains(' ')) raw = "https://" + raw;
            return Uri.TryCreate(raw, UriKind.Absolute, out var uri) && uri.Scheme == "https" ? raw : "";
        }
        catch { return ""; }
    }
}
