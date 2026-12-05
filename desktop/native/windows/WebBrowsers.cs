// Web browsers on Windows: any app registered to open an https address (what `window-text` treats
// as one), the supported browsers whose private windows are known, and how each says a window is
// private.
using System.Diagnostics;
using Microsoft.Win32;

internal static class WebBrowsers
{
    /// Browsers by image name, a browser even where the registry doesn't say so (a portable copy).
    private static readonly HashSet<string> Named = new(StringComparer.OrdinalIgnoreCase)
    {
        "chrome", "msedge", "firefox", "brave", "vivaldi", "opera", "arc", "chromium", "iexplore",
        "librewolf", "waterfox", "floorp", "zen", "thorium",
    };

    /// Seen saying a private window is private on Windows (2026-12-03, Windows 11): Edge 158's
    /// avatar button "InPrivate browsing" and title "… - [InPrivate] - Microsoft Edge", Chrome's
    /// avatar button "Incognito" (its window title doesn't say), Firefox's "Private browsing info"
    /// button and title "… - Mozilla Firefox Private Browsing". Keep it to browsers seen.
    private static readonly HashSet<string> Supported = new(StringComparer.OrdinalIgnoreCase)
    {
        "chrome", "msedge", "firefox",
    };

    /// What a supported browser's own controls (never the page) are called in a private window.
    /// Best effort: a profile named "Private" refuses a normal window too.
    private static readonly HashSet<string> PrivateLabels = new(StringComparer.OrdinalIgnoreCase)
    {
        "incognito", "inprivate", "inprivate browsing", "private", "private browsing",
        "private browsing info", "private window",
    };
    /// Endings of a browser view's name ("… - Google Chrome (Incognito)") or a window title.
    private static readonly string[] PrivateEndings =
    [
        " (incognito)", " - incognito", " (inprivate)", " - inprivate", " (private)", " - private",
        " private browsing",
    ];

    /// Each executable's answer to `IsWebBrowser`, by its path: an app's claims change only when it
    /// is reinstalled, and a browser installed later is a new path, asked afresh.
    private static readonly Dictionary<string, bool> Known = new(StringComparer.OrdinalIgnoreCase);

    /// Whether the app is a web browser: named one, or registered to open https addresses (the
    /// registry's RegisteredApplications and StartMenuInternet). A general rule, so a browser no
    /// list names is one too; another app that claims https is treated as one, leaning to refusing.
    public static bool IsWebBrowser(Process app)
    {
        if (Named.Contains(app.ProcessName)) return true;
        string? path;
        // GetFullPath expands an 8.3 short name (RUNNER~1), as Command does the registry's path:
        // a program started by its short path reports that path.
        try { path = System.IO.Path.GetFullPath(app.MainModule?.FileName ?? ""); }
        catch { return false; }
        if (string.IsNullOrEmpty(path)) return false;
        if (Known.TryGetValue(path, out var known)) return known;
        var browser = HttpsHandlers().Contains(path);
        Known[path] = browser;
        return browser;
    }

    public static bool IsSupported(Process app) => Supported.Contains(app.ProcessName);

    public static bool LabelsPrivate(string? name)
    {
        if (string.IsNullOrWhiteSpace(name)) return false;
        var label = name.Trim();
        return PrivateLabels.Contains(label) || EndsPrivate(label);
    }

    public static bool TitlesPrivate(string? title) =>
        title is not null && (title.Contains("[inprivate]", StringComparison.OrdinalIgnoreCase) || EndsPrivate(title));

    private static bool EndsPrivate(string text) =>
        PrivateEndings.Any(ending => text.EndsWith(ending, StringComparison.OrdinalIgnoreCase));

    /// The executables the registry names as opening https addresses, for this user and the machine.
    private static HashSet<string> HttpsHandlers()
    {
        var found = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
        {
            try
            {
                using var registered = hive.OpenSubKey(@"SOFTWARE\RegisteredApplications");
                foreach (var name in registered?.GetValueNames() ?? [])
                {
                    if (registered!.GetValue(name) is not string capabilities) continue;
                    using var urls = hive.OpenSubKey(capabilities + @"\URLAssociations");
                    if (urls?.GetValue("https") is string progId && Command(Registry.ClassesRoot, progId) is { } exe)
                        found.Add(exe);
                }
                using var internet = hive.OpenSubKey(@"SOFTWARE\Clients\StartMenuInternet");
                foreach (var client in internet?.GetSubKeyNames() ?? [])
                    if (Command(internet!, client) is { } exe) found.Add(exe);
            }
            catch (Exception error) when (error is System.Security.SecurityException or System.IO.IOException
                or UnauthorizedAccessException) { }
        }
        return found;
    }

    /// The program `key\name\shell\open\command` runs, as a full path.
    private static string? Command(RegistryKey key, string name)
    {
        using var command = key.OpenSubKey(name + @"\shell\open\command");
        if (command?.GetValue(null) is not string line) return null;
        line = Environment.ExpandEnvironmentVariables(line.Trim());
        var program = line.StartsWith('"')
            ? line[1..Math.Max(1, line.IndexOf('"', 1))]
            : line.Split(' ')[0];
        try { return System.IO.Path.GetFullPath(program); }
        catch { return null; }
    }
}
