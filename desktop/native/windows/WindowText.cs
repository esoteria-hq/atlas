// `window-text` on Windows: an app's window's visible text through UI Automation (never a picture), with its app, title and a browser page's address.
using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Windows.Automation;

internal static class WindowText
{
    public const int MaxCharacters = 30_000;
    private const int MaxVisited = 6000;
    private const int MaxDepth = 80;
    /// Short, since the helper answers one request at a time: a Compose press waits behind a read.
    private static readonly TimeSpan WalkTime = TimeSpan.FromSeconds(0.5);
    /// Control types whose value is text on the screen; any other's (a link's address, a window's
    /// document) is not.
    private static readonly HashSet<ControlType> ValueTypes = [ControlType.Edit, ControlType.ComboBox, ControlType.Document];
    /// Control types whose name is text on the screen; any other's is a control's name.
    private static readonly HashSet<ControlType> NamedTypes = [ControlType.Text, ControlType.Hyperlink];
    private static readonly TreeWalker Walker = TreeWalker.ControlViewWalker;
    internal static readonly CacheRequest Request = Build();

    /// The app (`pid`, else the front app) and its window's text, or the first refusal in the
    /// contract's order: secure input, a blocked app, an administrator's app, no window, a blocked
    /// host, a page it can't place, a private window. A refusal carries nothing read from the window.
    public static JsonObject Read(int? pid, Blocklist blocked)
    {
        Process app;
        if (pid is { } wanted)
        {
            try
            {
                app = Process.GetProcessById(wanted);
                if (wanted < 1 || app.HasExited) return Failure("app_not_running");
            }
            catch (Exception error) when (error is ArgumentException or InvalidOperationException
                or System.ComponentModel.Win32Exception) { return Failure("app_not_running"); }
        }
        else if (Front.Foreground().App is { } front) app = front;
        else return Failure("no_frontmost_app");
        if (Front.FocusIsPassword()) return Failure("secure_input");
        var name = Front.AppName(app);
        if (blocked.BlocksApp(name, app.ProcessName)) return Failure("blocked_app");
        // Windows keeps an administrator's window from a lower process's UI Automation.
        if (Front.OutranksUs((uint)app.Id)) return Failure("elevated_window");
        if (AppWindow.Frontmost(app.Id) is not { } window) return Failure("no_window");
        AutomationElement root;
        try { root = AutomationElement.FromHandle(window.Handle).GetUpdatedCache(Request); }
        catch (Exception error) when (Unreadable(error) || error is ArgumentException) { return Failure("no_window"); }
        string? url = null;
        var browser = WebBrowsers.IsWebBrowser(app);
        if (browser)
        {
            // A browser's window is read only once its page is placed: every page's address read
            // and none blocked, and its own controls all seen in a browser whose private windows
            // are known, none saying private.
            var page = BrowserPage.Scan(root, app.Id);
            if (page.Hosts.Any(blocked.BlocksHost)) return Failure("blocked_host");
            if (page.Urls.Count == 0 || !page.Placed || !WebBrowsers.IsSupported(app)) return Failure("unknown_page");
            if (page.SaysPrivate || WebBrowsers.TitlesPrivate(window.Title)) return Failure("private_window");
            url = page.Urls[0];
        }
        var walk = new Walk(window.Frame, browser, DateTime.UtcNow + WalkTime);
        walk.Visit(root, 0);
        // A password field may have taken the keyboard while the window was read.
        if (Front.FocusIsPassword()) return Failure("secure_input");
        var reply = new JsonObject { ["ok"] = true, ["app"] = name, ["pid"] = app.Id };
        if (!string.IsNullOrEmpty(window.Title)) reply["title"] = window.Title;
        if (url is not null) reply["url"] = url;
        reply["text"] = string.Join("\n", walk.Lines);
        reply["truncated"] = walk.Truncated;
        return reply;
    }

    private static JsonObject Failure(string error) => new() { ["ok"] = false, ["error"] = error };

    /// What a UI Automation provider throws when its element went away, or it hung or broke.
    internal static bool Unreadable(Exception error) => error is ElementNotAvailableException
        or System.Runtime.InteropServices.COMException or InvalidOperationException or TimeoutException;

    /// A web page's document: Chromium's and Electron's name themselves RootWebArea; in a browser
    /// every document is a page (Firefox's carry no id).
    internal static bool IsWebArea(AutomationElement element, bool browser) =>
        element.Cached.ControlType == ControlType.Document
        && (browser || element.Cached.AutomationId == "RootWebArea");

    /// A document the window doesn't show: Firefox keeps a preloaded new tab's page in the tree,
    /// marked off screen.
    internal static bool IsHiddenPage(AutomationElement element) =>
        element.Cached.ControlType == ControlType.Document && element.Cached.IsOffscreen;

    /// The window's tree in reading order, an element's text before its children's. An element
    /// wholly outside the window (scrolled away) is skipped with its children.
    private sealed class Walk(Win32.RECT window, bool browser, DateTime deadline)
    {
        public readonly List<string> Lines = [];
        public bool Truncated;
        private int characters;
        private int visited;

        public void Visit(AutomationElement element, int depth)
        {
            if (characters >= MaxCharacters || visited >= MaxVisited || DateTime.UtcNow >= deadline)
            {
                Truncated = true;
                return;
            }
            visited++;
            try
            {
                var rect = element.Cached.BoundingRectangle;
                if (!rect.IsEmpty && rect.Width > 0 && rect.Height > 0
                    && (rect.Right <= window.Left || rect.Left >= window.Right
                        || rect.Bottom <= window.Top || rect.Top >= window.Bottom)) return;
                if (IsHiddenPage(element) || Read(element)) return;
            }
            catch (Exception error) when (Unreadable(error)) { return; } // gone since its parent listed it, or its app broke
            if (depth >= MaxDepth)
            {
                Truncated = true;
                return;
            }
            try
            {
                for (var child = Walker.GetFirstChild(element, Request); child is not null && !Truncated;
                     child = Walker.GetNextSibling(child, Request))
                    Visit(child, depth + 1);
            }
            catch (Exception error) when (Unreadable(error)) { }
        }

        /// Adds the element's own text; true when that text was its whole content (a document read
        /// through its text pattern), so its children add nothing.
        private bool Read(AutomationElement element)
        {
            var type = element.Cached.ControlType;
            if (NamedTypes.Contains(type)) Add(element.Cached.Name);
            // A password field's value is never read, nor a web page's (its address).
            if (element.Cached.IsPassword || IsWebArea(element, browser) || !ValueTypes.Contains(type)) return false;
            if (element.GetCachedPropertyValue(AutomationElement.IsValuePatternAvailableProperty) is true)
            {
                Add(element.GetCurrentPropertyValue(ValuePattern.ValueProperty, true) as string);
                return false;
            }
            if (element.GetCachedPropertyValue(AutomationElement.IsTextPatternAvailableProperty) is not true
                || !element.TryGetCurrentPattern(TextPattern.Pattern, out var pattern) || pattern is not TextPattern text) return false;
            foreach (var range in text.GetVisibleRanges())
                foreach (var line in range.GetText(MaxCharacters - characters).Split('\n')) Add(line);
            return true;
        }

        /// One line of text; a repeat of the line before it (a link and its label) is dropped.
        private void Add(string? text)
        {
            var line = text?.Replace("\r\n", "\n").Replace('\r', '\n').Trim();
            if (string.IsNullOrEmpty(line) || (Lines.Count > 0 && line == Lines[^1])) return;
            var room = MaxCharacters - characters - (Lines.Count == 0 ? 0 : 1);
            if (room <= 0)
            {
                Truncated = true;
                return;
            }
            if (line.Length > room)
            {
                // Never half of a surrogate pair.
                line = line[..(char.IsHighSurrogate(line[room - 1]) ? room - 1 : room)];
                Truncated = true;
            }
            characters += line.Length + (Lines.Count == 0 ? 0 : 1);
            Lines.Add(line);
        }
    }

    private static CacheRequest Build()
    {
        var request = new CacheRequest { TreeScope = TreeScope.Element };
        foreach (var property in new[]
        {
            AutomationElement.ControlTypeProperty, AutomationElement.NameProperty, AutomationElement.AutomationIdProperty,
            AutomationElement.IsPasswordProperty, AutomationElement.BoundingRectangleProperty,
            AutomationElement.IsOffscreenProperty,
            AutomationElement.IsValuePatternAvailableProperty, AutomationElement.IsTextPatternAvailableProperty,
        }) request.Add(property);
        return request;
    }
}

/// A browser window's own controls, looked through breadth-first outside every page (0.3 s, 2,000
/// elements): each page's address (http or https), and whether a control says the window is
/// private. Never reads a page's contents.
internal sealed class BrowserPage
{
    private const int MaxUrl = 2000;
    private static readonly TimeSpan ScanTime = TimeSpan.FromSeconds(0.3);
    /// How long a browser's first read waits for its pages to appear: Chromium builds a page's tree
    /// only once a client asks (measured on Chrome 2026-12-03: about 310 ms after the first ask).
    private static readonly TimeSpan FirstExposure = TimeSpan.FromSeconds(0.5);
    private static readonly HashSet<int> Exposed = [];

    public readonly List<string> Urls = [];
    public readonly List<string> Hosts = [];
    public bool SaysPrivate { get; private set; }
    /// Every control seen within the bounds, and every page's address read.
    public bool Placed { get; private set; }

    public static BrowserPage Scan(AutomationElement window, int pid)
    {
        Expose(window, pid);
        var page = new BrowserPage();
        page.Walk(window);
        return page;
    }

    private static void Expose(AutomationElement window, int pid)
    {
        Exposed.RemoveWhere(each => !Running(each));
        if (!Exposed.Add(pid)) return;
        var document = new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Document);
        var waited = Stopwatch.StartNew();
        while (waited.Elapsed < FirstExposure)
        {
            try { if (window.FindFirst(TreeScope.Descendants, document) is not null) return; }
            catch (Exception error) when (WindowText.Unreadable(error)) { return; }
            Thread.Sleep(50);
        }
    }

    private void Walk(AutomationElement window)
    {
        var deadline = DateTime.UtcNow + ScanTime;
        var queue = new Queue<AutomationElement>([window]);
        var seen = 0;
        var addressed = true;
        try
        {
            while (queue.TryDequeue(out var element))
            {
                if (++seen > 2000 || DateTime.UtcNow >= deadline) return;
                if (WindowText.IsHiddenPage(element)) continue;
                if (WindowText.IsWebArea(element, true))
                {
                    if (Address(element) is { } page)
                    {
                        Urls.Add(page.AbsoluteUri.Length <= MaxUrl ? page.AbsoluteUri : page.AbsoluteUri[..MaxUrl]);
                        Hosts.Add(page.Host);
                    }
                    else addressed = false;
                    continue;
                }
                if (!SaysPrivate && WebBrowsers.LabelsPrivate(element.Cached.Name)) SaysPrivate = true;
                for (var child = TreeWalker.ControlViewWalker.GetFirstChild(element, WindowText.Request); child is not null;
                     child = TreeWalker.ControlViewWalker.GetNextSibling(child, WindowText.Request))
                    queue.Enqueue(child);
            }
        }
        // A control that can't be read leaves the scan incomplete, never passing as empty.
        catch (Exception error) when (WindowText.Unreadable(error)) { return; }
        Placed = addressed;
    }

    /// A page's http or https address: its document's value.
    private static Uri? Address(AutomationElement document)
    {
        if (document.GetCachedPropertyValue(AutomationElement.IsValuePatternAvailableProperty) is not true
            || document.GetCurrentPropertyValue(ValuePattern.ValueProperty, true) is not string value
            || !Uri.TryCreate(value.Trim(), UriKind.Absolute, out var page)
            || (page.Scheme != Uri.UriSchemeHttp && page.Scheme != Uri.UriSchemeHttps)) return null;
        return page;
    }

    private static bool Running(int pid)
    {
        try { return !Process.GetProcessById(pid).HasExited; }
        catch { return false; }
    }
}
