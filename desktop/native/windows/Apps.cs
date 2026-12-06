// `app-list` and `app-resolve`: the user's apps an app-* command can drive, and opening one without activating it.
//
// An app is a process with a taskbar button. Its `bundle_id` is its executable's file name
// ("notepad.exe"); its name is a Store app's Start menu name, else the executable's description
// ("Notepad"), as `frontmost` gives it. Installed apps are found by name in the Start menu's Apps
// folder (desktop and Store apps alike), and by executable through App Paths and the search path.
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Microsoft.Win32;

internal static class Apps
{
    // A Store app's first launch after Windows starts took 4.3-5.6 s to its window on GitHub's ARM
    // runners, after a lookup of 0.6 s (2026-12-04).
    private static readonly TimeSpan LaunchTimeout = TimeSpan.FromSeconds(10);
    private const string AppsFolder = "shell:::{4234d49b-0245-4df3-b780-3893943456e1}";
    private const string AppPaths = @"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\";

    /// Where an installed app opens from: a file, or a Start menu entry (`shell:AppsFolder\<id>`,
    /// a Store app's id holding "!").
    private sealed record Installed(string Open, string? AppId);

    public static JsonObject List() => new()
    {
        ["ok"] = true,
        ["apps"] = new JsonArray(Running().Select(app => (JsonNode)AppTarget.Describe(app)).ToArray()),
    };

    /// The running app with this executable or name (either ignoring case), or with `launch` the
    /// installed one opened with SW_SHOWNOACTIVATE while the foreground is locked (`Open`).
    public static JsonObject Resolve(string? name, string? bundleId, bool launch)
    {
        var deadline = DateTime.UtcNow + LaunchTimeout;
        if (Running().FirstOrDefault(app => Matches(app, name, bundleId)) is { } running)
            return Resolved(running, false);
        var installed = bundleId is not null ? ByExecutable(bundleId) : ByName(name!, deadline);
        if (installed is null) return AppCommands.Failure("app_not_found");
        if (!launch) return AppCommands.Failure("app_not_running");
        var launched = Open(installed, name, bundleId, deadline);
        return launched is null ? AppCommands.Failure("launch_failed") : Resolved(launched, true);
    }

    private static JsonObject Resolved(Process app, bool launched) =>
        new() { ["ok"] = true, ["app"] = AppTarget.Describe(app), ["launched"] = launched };

    /// Every process with a taskbar button, frontmost first.
    private static List<Process> Running()
    {
        var seen = new HashSet<int>();
        var apps = new List<Process>();
        foreach (var top in TopWindow.All())
        {
            if (!top.OnTaskbar() || !seen.Add(top.Pid)) continue;
            try { apps.Add(Process.GetProcessById(top.Pid)); }
            catch (ArgumentException) { }
        }
        return apps;
    }

    private static bool Matches(Process app, string? name, string? bundleId)
    {
        if (bundleId is not null) return Executable(bundleId).Equals(app.ProcessName + ".exe", StringComparison.OrdinalIgnoreCase);
        return name is not null && (Front.AppName(app).Equals(name, StringComparison.OrdinalIgnoreCase)
            || app.ProcessName.Equals(name, StringComparison.OrdinalIgnoreCase));
    }

    private static string Executable(string bundleId) =>
        bundleId.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) ? bundleId : bundleId + ".exe";

    /// App Paths (the user's, then the machine's), then the search path: System32, the Windows folder, PATH.
    private static Installed? ByExecutable(string bundleId)
    {
        if (bundleId.IndexOfAny(['\\', '/', ':']) >= 0) return null;
        var file = Executable(bundleId);
        foreach (var hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
        {
            using var key = hive.OpenSubKey(AppPaths + file);
            if (key?.GetValue(null) is string path && File.Exists(Environment.ExpandEnvironmentVariables(path.Trim('"'))))
                return new Installed(Environment.ExpandEnvironmentVariables(path.Trim('"')), null);
        }
        var found = new StringBuilder(1024);
        return AppWin32.SearchPath(null, file, null, found.Capacity, found, IntPtr.Zero) is > 0 and < 1024
            ? new Installed(found.ToString(), null)
            : null;
    }

    /// The Start menu entry with this name, through the shell's Apps folder (an STA COM object).
    /// Its first read after Windows starts can be slow, so it may take the whole launch budget, and
    /// one that runs past it is `automation_failed`, never a missing app.
    private static Installed? ByName(string name, DateTime deadline)
    {
        if (name.IndexOfAny(['\\', '/']) >= 0) return null;
        var finished = OnSta(() =>
        {
            var shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application")!);
            dynamic items = ((dynamic)shell!).NameSpace(AppsFolder).Items();
            for (var index = 0; index < (int)items.Count; index++)
            {
                dynamic item = items.Item(index);
                if (!string.Equals((string)item.Name, name, StringComparison.OrdinalIgnoreCase)) continue;
                string id = item.Path;
                return new Installed(@"shell:AppsFolder\" + id, id);
            }
            return null;
        }, deadline - DateTime.UtcNow, out var installed);
        return finished ? installed : throw new Refusal("automation_failed");
    }

    /// Opens it without activating it, then waits for its taskbar window: the process it started,
    /// or a running app that matches the request or the Store app's id.
    private static Process? Open(Installed installed, string? name, string? bundleId, DateTime deadline)
    {
        // A process started by the front app may take the foreground, and so may whatever it starts:
        // the helper is Atlas's, so an app it opened came to the front whatever nShow said. The lock
        // holds while it opens; it only takes when the helper could have handed the front on. It
        // holds until the app's window shows: let go as ShellExecuteEx returns, or once the new
        // process is input-idle, System Information and Notepad still came to the front when
        // their window showed (measured 2026-12-04, a key just pressed in the helper's parent).
        AppWin32.LockSetForegroundWindow(AppWin32.LSFW_LOCK);
        try { return Started(installed, name, bundleId, deadline); }
        finally { AppWin32.LockSetForegroundWindow(AppWin32.LSFW_UNLOCK); }
    }

    /// An app that is still opening when the time runs out is `automation_failed`: it may yet open.
    /// A launcher that hands the app to another process and exits (`calc.exe`, "Windows
    /// Calculator", opens `ms-calculator:`, and Windows starts `CalculatorApp.exe` from sihost)
    /// opened an app that started while it ran and that its description names: Calculator started
    /// 44-57 ms into calc.exe's 200-250 ms (12 launches on Windows 11, 2026-12-06). An app that
    /// started after, as Settings opened a second after `powercfg.exe` ("Power Settings
    /// Command-Line Tool"), is not the launcher's; nothing else ties them.
    private static Process? Started(Installed installed, string? name, string? bundleId, DateTime deadline)
    {
        var description = installed.AppId is null ? Description(installed.Open) : null;
        var finished = OnSta(() =>
        {
            var info = new AppWin32.SHELLEXECUTEINFO
            {
                cbSize = System.Runtime.InteropServices.Marshal.SizeOf<AppWin32.SHELLEXECUTEINFO>(),
                fMask = AppWin32.SEE_MASK_NOCLOSEPROCESS | AppWin32.SEE_MASK_NOASYNC | AppWin32.SEE_MASK_FLAG_NO_UI,
                lpFile = installed.Open,
                nShow = AppWin32.SW_SHOWNOACTIVATE,
            };
            return AppWin32.ShellExecuteEx(ref info) ? info.hProcess : (IntPtr?)null;
        }, deadline - DateTime.UtcNow, out var launched);
        if (!finished) throw new Refusal("automation_failed");
        if (launched is not { } launcher) return null;
        try
        {
            var started = launcher == IntPtr.Zero ? 0 : AppWin32.GetProcessId(launcher);
            while (DateTime.UtcNow < deadline)
            {
                var running = Running();
                var opened = running.FirstOrDefault(each => each.Id == started || Matches(each, name, bundleId)
                    || (installed.AppId is { } id && id.Contains('!') && StartMenu.AppId(each) == id));
                if (opened is null && description is not null && Lifetime(launcher) is { } ran)
                    opened = running.FirstOrDefault(each => Began(each.Id) is { } began
                        && began >= ran.Began && began <= ran.Ended && Names(description, Front.AppName(each)));
                if (opened is not null) return opened;
                Thread.Sleep(100);
            }
        }
        finally
        {
            if (launcher != IntPtr.Zero) Win32.CloseHandle(launcher);
        }
        throw new Refusal("automation_failed");
    }

    private static string? Description(string file)
    {
        try { return FileVersionInfo.GetVersionInfo(file).FileDescription?.Trim(); }
        catch (Exception error) when (error is FileNotFoundException or ArgumentException) { return null; }
    }

    /// The description holds the app's name as whole words: "Windows Calculator" names "Calculator".
    private static bool Names(string description, string app) =>
        Regex.IsMatch(description, $@"(?<!\w){Regex.Escape(app)}(?!\w)", RegexOptions.IgnoreCase);

    /// When the launcher started and exited, as file times, once it has exited.
    private static (long Began, long Ended)? Lifetime(IntPtr launcher) =>
        launcher != IntPtr.Zero
        && AppWin32.WaitForSingleObject(launcher, 0) == AppWin32.WAIT_OBJECT_0
        && AppWin32.GetProcessTimes(launcher, out var began, out var ended, out _, out _)
            ? (began, ended)
            : null;

    /// When the process started, as a file time; null once it is gone.
    private static long? Began(int pid)
    {
        var process = Win32.OpenProcess(Win32.PROCESS_QUERY_LIMITED_INFORMATION, false, (uint)pid);
        if (process == IntPtr.Zero) return null;
        try { return AppWin32.GetProcessTimes(process, out var began, out _, out _, out _) ? began : null; }
        finally { Win32.CloseHandle(process); }
    }

    /// The work on its own STA thread, as the shell requires: whether it finished within `timeout`
    /// without throwing, and what it returned then.
    private static bool OnSta<T>(Func<T?> work, TimeSpan timeout, out T? result)
    {
        T? answer = default;
        var done = false;
        var worker = new Thread(() =>
        {
            try { answer = work(); done = true; }
            catch { }
        }) { IsBackground = true };
        worker.SetApartmentState(ApartmentState.STA);
        worker.Start();
        var finished = timeout > TimeSpan.Zero && worker.Join(timeout) && done;
        result = finished ? answer : default;
        return finished;
    }
}
