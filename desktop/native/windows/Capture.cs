// `capture` on Windows (old Atlas packages/capture/native-win/Program.cs Windows, Selection,
// Screenshot): the foreground window's app, title and, in a browser, its address through UI
// Automation; the highlighted text through UI Automation, else in a browser a Ctrl+C round trip
// that puts the whole clipboard back; and the window's own picture (PrintWindow, so the capsule
// above it is never in it), longest edge at most 1400 px, JPEG. Never a picture or the highlight of
// a password field or a blocked app or page.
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

internal static class Capture
{
    private const int MaxEdge = 1400;
    private const int MaxUrl = 2000;
    private const int MaxSelection = 8000;

    private static readonly HashSet<string> Browsers = new(StringComparer.OrdinalIgnoreCase)
    {
        "chrome", "msedge", "brave", "vivaldi", "opera", "arc", "firefox", "chromium",
    };

    private static readonly string[] AddressBarNames =
    {
        "Address and search bar", "Search or enter web address", "Search with Google or enter address",
        "Search or enter address", "Address field", "Address bar", "Search or enter an address",
    };

    public static JsonObject Take(Blocklist blocked)
    {
        var (window, app) = Front.Foreground();
        if (window == IntPtr.Zero || app is null)
            return new JsonObject { ["ok"] = false, ["error"] = "no_frontmost_app" };
        var name = Front.AppName(app);
        var reply = new JsonObject { ["ok"] = true, ["app"] = name, ["pid"] = app.Id };
        if (Front.Title(window) is { } title) reply["title"] = title;
        var browser = Browsers.Contains(app.ProcessName);
        var url = browser ? AddressOf(window) : null;
        if (url is not null) reply["url"] = url;
        var password = Front.FocusIsPassword();
        var isBlocked = blocked.Matches(name, app.ProcessName, url);
        if (!isBlocked && !password)
        {
            var selection = Front.SelectedText();
            if (selection.Length == 0 && browser) selection = SelectionCopy.CopySelection();
            if (selection.Length > 0)
                reply["selection"] = selection.Length > MaxSelection ? selection[..MaxSelection] : selection;
        }
        var frame = Front.Frame(window);
        string? why = password ? "secure_input" : isBlocked ? "blocked_app" : frame is null ? "no_window" : null;
        if (why is null && frame is { } shown)
        {
            var picture = Picture(window, shown);
            if (picture is null) why = "capture_failed";
            else
            {
                reply["image"] = new JsonObject { ["media_type"] = "image/jpeg", ["data"] = picture };
                reply["bounds"] = new JsonObject
                {
                    ["x"] = shown.Left,
                    ["y"] = shown.Top,
                    ["width"] = shown.Right - shown.Left,
                    ["height"] = shown.Bottom - shown.Top,
                };
            }
        }
        if (why is not null) reply["no_image"] = why;
        return reply;
    }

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

    /// The window drawn by itself, cropped to its frame, scaled to fit 1400 px; null on failure.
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

/// The Ctrl+C round trip a browser needs (its web content gives UI Automation no selection, old
/// Atlas ADR-760): every clipboard format kept, Ctrl+C, up to 400 ms for the clipboard to move, read,
/// everything put back whether or not the read worked. An unmoved clipboard means nothing was
/// highlighted. On an STA thread, as the
/// clipboard requires.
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
