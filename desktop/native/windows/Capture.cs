// `capture` on Windows (old Atlas packages/capture/native-win/Program.cs Windows, Selection,
// Screenshot): the foreground window's app, title, address, highlighted text and own picture
// (PrintWindow, so the capsule above it is never in it); never of a password field or a blocked app or page.
using System.Drawing;
using System.Drawing.Imaging;
using System.Text.Json.Nodes;
using System.Windows.Automation;

internal sealed record Blocklist(string[] Apps, string[] Hosts)
{
    public static readonly Blocklist None = new([], []);

    /// `{"apps"?: [...], "hosts"?: [...]}`; null for any other shape (bad_request).
    public static Blocklist? Parse(JsonNode? value)
    {
        if (value is null) return None;
        if (value is not JsonObject blocked) return null;
        var apps = Strings(blocked["apps"]);
        var hosts = Strings(blocked["hosts"]);
        return apps is null || hosts is null ? null : new Blocklist(apps, hosts);
    }

    public bool Matches(string app, string image, string? url) =>
        BlocksApp(app, image)
        || (url is not null && Uri.TryCreate(url, UriKind.Absolute, out var page) && BlocksHost(page.Host));

    /// The app's name starts with an entry, or its image name equals one, ignoring case.
    public bool BlocksApp(string app, string image)
    {
        var name = app.ToLowerInvariant();
        return Apps.Any(entry => name.StartsWith(entry.ToLowerInvariant())
            || image.Equals(entry, StringComparison.OrdinalIgnoreCase));
    }

    /// The host is an entry or under one, ignoring case and a trailing DNS root dot.
    public bool BlocksHost(string host)
    {
        var bare = host.TrimEnd('.');
        return Hosts.Any(entry => bare.Equals(entry, StringComparison.OrdinalIgnoreCase)
            || bare.EndsWith("." + entry, StringComparison.OrdinalIgnoreCase));
    }

    private static string[]? Strings(JsonNode? value)
    {
        if (value is null) return [];
        if (value is not JsonArray list) return null;
        var found = new List<string>();
        foreach (var each in list)
        {
            if (each is not JsonValue text || !text.TryGetValue<string>(out var entry)) return null;
            found.Add(entry);
        }
        return [.. found];
    }
}

internal static class CaptureTarget
{
    internal sealed record Snapshot(
        string Token, int Pid, IntPtr Window, IntPtr Focus, string? Url, bool Browser,
        bool Insertable, Blocklist Blocked);

    private static readonly object Gate = new();
    private static Snapshot? current;

    public static void Clear() { lock (Gate) current = null; }

    public static string Remember(
        int pid, IntPtr window, IntPtr focus, string? url, bool browser, bool insertable, Blocklist blocked)
    {
        var token = Guid.NewGuid().ToString();
        lock (Gate) current = new Snapshot(token, pid, window, focus, url, browser, insertable, blocked);
        return token;
    }

    public static bool MatchesInsert(string token)
    {
        Snapshot? saved;
        lock (Gate) saved = current;
        if (saved is null || saved.Token != token || !saved.Insertable || Front.FocusIsPassword())
            return false;
        return SameForeground(saved);
    }

    public static bool TrySelection(string token, out Snapshot? matched)
    {
        Snapshot? saved;
        lock (Gate) saved = current;
        if (saved is null || saved.Token != token || Front.FocusIsPassword() || !SameForeground(saved))
        {
            matched = null;
            return false;
        }
        matched = saved;
        return true;
    }

    private static bool SameForeground(Snapshot saved)
    {
        var window = Win32.GetForegroundWindow();
        if (window != saved.Window) return false;
        var app = Front.AppOf(window);
        if (app is null || app.Id != saved.Pid) return false;
        if (saved.Focus != IntPtr.Zero && Typing.FocusOf(window) != saved.Focus) return false;
        return true;
    }
}

internal static class Capture
{
    private const int MaxEdge = 1400;
    private const int MaxUrl = 2000;
    private const int MaxSelection = 8000;

    private static readonly string[] AddressBarNames =
    {
        "Address and search bar", "Search or enter web address", "Search with Google or enter address",
        "Search or enter address", "Address field", "Address bar", "Search or enter an address",
    };

    public static JsonObject Take(Blocklist blocked, string? expectedApp = null)
    {
        CaptureTarget.Clear();
        var (window, app) = Front.Foreground();
        if (window == IntPtr.Zero || app is null) return Failure("no_frontmost_app");
        var name = Front.AppName(app);
        if (expectedApp is not null && expectedApp != name) return Failure("target_changed");
        if (Front.FocusIsPassword()) return Refused(name, app.Id, "secure_input");
        if (blocked.BlocksApp(name, app.ProcessName)) return Refused(name, app.Id, "blocked_app");
        var title = Front.Title(window);
        var browser = WebBrowsers.IsWebBrowser(app);
        string? url = null;
        if (browser)
        {
            var refusal = CheckBrowserPrivacy(window, app, name, title, blocked, out url);
            if (refusal is not null) return Refused(name, app.Id, refusal);
        }
        var reply = new JsonObject { ["ok"] = true, ["app"] = name, ["pid"] = app.Id };
        if (title is not null) reply["title"] = title;
        if (url is not null) reply["url"] = url;
        var selection = Front.SelectedText();
        if (selection.Length == 0 && browser && !ModifiersHeld()) selection = SelectionCopy.CopySelection();
        if (selection.Length > 0)
            reply["selection"] = selection.Length > MaxSelection ? selection[..MaxSelection] : selection;
        if (Front.FocusIsPassword()) return Refused(name, app.Id, "secure_input");
        var frame = Front.Frame(window);
        string? why = frame is null ? "no_window" : null;
        if (why is null && frame is { } shown)
        {
            var picture = Picture(window, shown);
            if (picture is null) why = "capture_failed";
            else
            {
                reply["image"] = new JsonObject { ["media_type"] = "image/jpeg", ["data"] = picture };
                reply["bounds"] = new JsonObject
                {
                    ["x"] = shown.Left, ["y"] = shown.Top,
                    ["width"] = shown.Right - shown.Left, ["height"] = shown.Bottom - shown.Top,
                };
            }
        }
        if (Front.FocusIsPassword()) return Refused(name, app.Id, "secure_input");
        if (Win32.GetForegroundWindow() != window) return Failure("target_changed");
        if (why is not null) reply["no_image"] = why;
        var focus = Typing.FocusOf(window);
        var insertable = !Front.OutranksUs((uint)app.Id) && focus != IntPtr.Zero && Front.FocusKind() != "not_editable";
        var token = CaptureTarget.Remember(app.Id, window, focus, url, browser, insertable, blocked);
        reply["selection_target"] = token;
        if (insertable) reply["target"] = token;
        return reply;
    }

    public static JsonObject Selection(string target)
    {
        if (!CaptureTarget.TrySelection(target, out var saved) || saved is null)
            return ChangedTarget();
        if (saved.Browser)
        {
            var app = Front.AppOf(saved.Window);
            if (app is null) return ChangedTarget();
            var refusal = CheckBrowserPrivacy(
                saved.Window, app, Front.AppName(app), Front.Title(saved.Window), saved.Blocked, out var url);
            if (refusal is not null || url != saved.Url) return ChangedTarget();
        }
        var selection = Front.SelectedText();
        if (selection.Length == 0 && saved.Browser && !ModifiersHeld())
            selection = SelectionCopy.CopySelection();
        if (!CaptureTarget.TrySelection(target, out _)) return ChangedTarget();
        var reply = new JsonObject { ["ok"] = true };
        if (selection.Length > 0)
            reply["selection"] = selection.Length > MaxSelection ? selection[..MaxSelection] : selection;
        return reply;
    }

    private static string? CheckBrowserPrivacy(
        IntPtr window, System.Diagnostics.Process app, string name, string? title, Blocklist blocked, out string? url)
    {
        url = null;
        if (WebBrowsers.TitlesPrivate(title)) return "private_window";
        var page = ScanBrowser(window, app.Id);
        if (page?.SaysPrivate == true) return "private_window";
        if (page is not null && page.Hosts.Any(blocked.BlocksHost)) return "blocked_app";
        url = page?.Urls.FirstOrDefault() ?? AddressOf(window);
        if (blocked.Matches(name, app.ProcessName, url)) return "blocked_app";
        return null;
    }

    private static BrowserPage? ScanBrowser(IntPtr window, int pid)
    {
        var read = Task.Run(() =>
        {
            try
            {
                var root = AutomationElement.FromHandle(window).GetUpdatedCache(WindowText.Request);
                return BrowserPage.Scan(root, pid);
            }
            catch { return null; }
        });
        return read.Wait(1_500) ? read.Result : null;
    }

    private static bool ModifiersHeld() =>
        ((Win32.GetAsyncKeyState(Win32.VK_CONTROL) | Win32.GetAsyncKeyState(Win32.VK_MENU)
            | Win32.GetAsyncKeyState(Win32.VK_SHIFT) | Win32.GetAsyncKeyState(Win32.VK_LWIN)
            | Win32.GetAsyncKeyState(Win32.VK_RWIN)) & 0x8000) != 0;

    private static JsonObject Refused(string app, int pid, string why)
    {
        CaptureTarget.Clear();
        return new JsonObject { ["ok"] = true, ["app"] = app, ["pid"] = pid, ["no_image"] = why };
    }

    private static JsonObject ChangedTarget()
    {
        CaptureTarget.Clear();
        return Failure("target_changed");
    }

    private static JsonObject Failure(string error) => new() { ["ok"] = false, ["error"] = error };

    /// The browser's address, http or https only, through UI Automation: the address bar by its
    /// names first, else the window's first edit field (a localized Windows names it otherwise).
    private static string? AddressOf(IntPtr window)
    {
        var read = Task.Run(() =>
        {
            try
            {
                var root = AutomationElement.FromHandle(window);
                Condition names = new OrCondition(AddressBarNames
                    .Select(n => (Condition)new PropertyCondition(AutomationElement.NameProperty, n)).ToArray());
                var edit = new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit);
                var bar = root.FindFirst(TreeScope.Descendants, new AndCondition(edit, names))
                    ?? root.FindFirst(TreeScope.Descendants, edit);
                if (bar is null || !bar.TryGetCurrentPattern(ValuePattern.Pattern, out var pattern)
                    || pattern is not ValuePattern value) return null;
                var raw = (value.Current.Value ?? "").Trim();
                // Chromium hides the scheme; a phrase with no dot, or a space, is a search.
                if (!raw.Contains("://"))
                {
                    if (!raw.Contains('.') || raw.Contains(' ')) return null;
                    raw = "https://" + raw;
                }
                return Uri.TryCreate(raw, UriKind.Absolute, out var page)
                    && (page.Scheme == "https" || page.Scheme == "http") && raw.Length <= MaxUrl
                        ? raw
                        : null;
            }
            catch { return null; }
        });
        return read.Wait(2_000) ? read.Result : null;
    }

    private static string? Picture(IntPtr window, Win32.RECT frame)
    {
        try
        {
            using var drawn = WindowPicture.Draw(window, frame);
            if (drawn is null) return null;
            var scale = Math.Min(1.0, (double)MaxEdge / Math.Max(drawn.Width, drawn.Height));
            var size = new Size(Math.Max(1, (int)Math.Round(drawn.Width * scale)), Math.Max(1, (int)Math.Round(drawn.Height * scale)));
            using var shown = new Bitmap(size.Width, size.Height, PixelFormat.Format24bppRgb);
            using (var canvas = Graphics.FromImage(shown))
                canvas.DrawImage(drawn, new Rectangle(Point.Empty, size), new Rectangle(0, 0, drawn.Width, drawn.Height), GraphicsUnit.Pixel);
            return WindowPicture.Jpeg(shown);
        }
        catch { return null; }
    }
}

/// The Ctrl+C round trip a browser needs (its web content gives UI Automation no selection): every
/// clipboard format kept, up to 400 ms for the clipboard to move, everything put back; an unmoved
/// clipboard means nothing was highlighted. On an STA thread, as the clipboard requires.
internal static class SelectionCopy
{
    public static string CopySelection()
    {
        var copied = "";
        var worker = new Thread(() =>
        {
            System.Windows.Forms.DataObject? kept;
            try { kept = Snapshot(); }
            catch { return; }
            var moved = false;
            try
            {
                var before = Win32.GetClipboardSequenceNumber();
                Typing.SendChord(Win32.VK_CONTROL, 'C');
                var deadline = Environment.TickCount64 + 400;
                while (Win32.GetClipboardSequenceNumber() == before && Environment.TickCount64 < deadline)
                    Thread.Sleep(15);
                moved = Win32.GetClipboardSequenceNumber() != before;
                if (moved && System.Windows.Forms.Clipboard.ContainsText())
                    copied = System.Windows.Forms.Clipboard.GetText();
            }
            catch { }
            finally
            {
                // Once the copy replaced the user's clipboard it goes back, even when reading it
                // failed (the browser may still hold the clipboard open: hence the retries).
                if (moved)
                {
                    try
                    {
                        if (kept is not null) System.Windows.Forms.Clipboard.SetDataObject(kept, true, 10, 20);
                        else System.Windows.Forms.Clipboard.Clear();
                    }
                    catch { }
                }
            }
        });
        worker.SetApartmentState(ApartmentState.STA);
        worker.Start();
        return worker.Join(2_000) ? copied : "";
    }

    private static System.Windows.Forms.DataObject? Snapshot()
    {
        var live = System.Windows.Forms.Clipboard.GetDataObject();
        if (live is null) return null;
        var copy = new System.Windows.Forms.DataObject();
        var any = false;
        foreach (var format in live.GetFormats(false))
        {
            try
            {
                if (live.GetData(format, false) is not { } data) continue;
                copy.SetData(format, false, data);
                any = true;
            }
            catch { }
        }
        return any ? copy : null;
    }
}
