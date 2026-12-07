// `app-state` on Windows: one window's UI Automation tree (the control view), bounded, with element ids later app-* commands act on.
//
// Each element comes with its properties in the same cross-process call (a cache request), as the
// Mac reads all of an element's attributes in one round trip. A password field's value is never
// asked for: it is read only after the element is known not to be one.
using System.Text.Json.Nodes;
using System.Windows.Automation;

internal static class AppState
{
    public const string PasswordSubrole = "password";
    private const int MaxElements = 400;
    private const int MaxVisited = 3000;
    private const int MaxDepth = 40;
    private const int MaxText = 200;
    private const int WalkMs = 2_000;
    /// What the walk leaves of the request's 3 s for the focused element and the snapshot.
    private const int AfterWalkMs = 500;
    /// Control types drawn only to group others: left out unless they carry text or an action.
    private static readonly HashSet<ControlType> Layout = [ControlType.Pane, ControlType.Group, ControlType.Custom];
    private static readonly TreeWalker Walker = TreeWalker.ControlViewWalker;
    private static readonly CacheRequest Request = Build();

    /// The reply: the app, the window and the canvas scale, every window on this desktop, a new
    /// `snapshot` and its `elements` in reading order (a parent before its children).
    public static JsonObject Read(int pid, long? windowId, bool menus, Deadline deadline)
    {
        var app = AppTarget.App(pid);
        var window = AppWindow.Resolve(pid, windowId);
        var reply = new JsonObject
        {
            ["ok"] = true,
            ["app"] = AppTarget.Describe(app),
            ["window"] = window.Described(),
            ["scale"] = window.Scale,
            ["windows"] = new JsonArray(AppWindow.All(pid).Select(each => (JsonNode)each.Described()).ToArray()),
        };
        AutomationElement root;
        try { root = AutomationElement.FromHandle(window.Handle).GetUpdatedCache(Request); }
        catch (ElementNotAvailableException) { throw new Refusal(windowId is null ? "no_window" : "window_not_found"); }
        var walk = new Walk(window, menus, Math.Min(Environment.TickCount64 + WalkMs, deadline.At - AfterWalkMs));
        walk.Visit(root, null, 0);
        var focused = Focused(pid, window)?.GetRuntimeId();
        reply["snapshot"] = AppSnapshots.Save(pid, walk.Handles, deadline);
        reply["elements"] = walk.Listed;
        reply["truncated"] = walk.Truncated;
        if (focused is not null)
        {
            var index = walk.RuntimeIds.FindIndex(id => id.SequenceEqual(focused));
            if (index >= 0) reply["focused"] = index;
        }
        return reply;
    }

    /// The app's focused element: UI Automation's when the app is in front, else the control its
    /// thread keeps focus in.
    public static AutomationElement? Focused(int pid, AppWindow window)
    {
        try
        {
            if (Front.Foreground().App?.Id == pid) return AutomationElement.FocusedElement;
            var focus = window.FocusedHandle();
            return focus == IntPtr.Zero ? null : AutomationElement.FromHandle(focus);
        }
        catch { return null; }
    }

    private sealed class Walk(AppWindow window, bool menus, long endsAt)
    {
        public readonly List<AutomationElement> Handles = [];
        public readonly List<int[]> RuntimeIds = [];
        public readonly JsonArray Listed = new();
        public bool Truncated;
        private int visited;

        public void Visit(AutomationElement element, int? parent, int depth)
        {
            if (Handles.Count >= MaxElements || visited >= MaxVisited || Environment.TickCount64 >= endsAt)
            {
                Truncated = true;
                return;
            }
            visited++;
            var childParent = parent;
            try
            {
                var type = element.Cached.ControlType;
                if (type == ControlType.MenuBar && !menus) return;
                var actions = AppAction.ListedFor(element);
                var fields = ElementFields(element, type, actions, window);
                if (WorthListing(type, fields, actions))
                {
                    if (parent is { } listedParent) fields["parent"] = listedParent;
                    fields["id"] = Handles.Count;
                    childParent = Handles.Count;
                    Handles.Add(element);
                    RuntimeIds.Add(element.GetCachedPropertyValue(AutomationElement.RuntimeIdProperty) as int[] ?? []);
                    Listed.Add(fields);
                }
            }
            catch (ElementNotAvailableException) { return; }
            if (depth >= MaxDepth) return;
            try
            {
                for (var child = Walker.GetFirstChild(element, Request); child is not null && !Truncated;
                     child = Walker.GetNextSibling(child, Request))
                    Visit(child, childParent, depth + 1);
            }
            catch (ElementNotAvailableException) { }
            // A part whose children UI Automation can't list (E_UNEXPECTED in Windows 11's own
            // Notepad 11.2501) leaves them out; the rest of the window still reads.
            catch (System.Runtime.InteropServices.COMException) { }
        }
    }

    private static JsonObject ElementFields(AutomationElement element, ControlType type, List<string> actions, AppWindow window)
    {
        var fields = new JsonObject { ["role"] = type.ProgrammaticName.Split('.')[^1] };
        var password = element.Cached.IsPassword;
        if (password) fields["subrole"] = PasswordSubrole;
        if (element.Cached.Name is { Length: > 0 } name) fields["title"] = Clip(name);
        if (element.Cached.HelpText is { Length: > 0 } help) fields["description"] = Clip(help);
        var hasValue = element.GetCachedPropertyValue(AutomationElement.IsValuePatternAvailableProperty) is true;
        var hasRange = element.GetCachedPropertyValue(AutomationElement.IsRangeValuePatternAvailableProperty) is true;
        if (!password && hasValue
            && element.GetCurrentPropertyValue(ValuePattern.ValueProperty, true) is string { Length: > 0 } text)
            fields["value"] = Clip(text);
        else if (hasRange && element.GetCachedPropertyValue(RangeValuePattern.ValueProperty, true) is double number)
            fields["value"] = number;
        if (Settable(element, hasValue, hasRange)) fields["settable"] = true;
        if (!element.Cached.IsEnabled) fields["enabled"] = false;
        if (element.Cached.HasKeyboardFocus) fields["focused"] = true;
        if (element.GetCachedPropertyValue(SelectionItemPattern.IsSelectedProperty, true) is true) fields["selected"] = true;
        var rect = element.Cached.BoundingRectangle;
        if (!rect.IsEmpty && rect.Width > 0 && rect.Height > 0) fields["frame"] = window.CanvasRect(rect);
        if (actions.Count > 0)
        {
            var listed = new JsonArray();
            foreach (var action in actions) listed.Add(JsonValue.Create(action));
            fields["actions"] = listed;
        }
        return fields;
    }

    private static bool Settable(AutomationElement element, bool hasValue, bool hasRange) =>
        (hasValue && element.GetCachedPropertyValue(ValuePattern.IsReadOnlyProperty, true) is false)
        || (hasRange && element.GetCachedPropertyValue(RangeValuePattern.IsReadOnlyProperty, true) is false);

    private static bool WorthListing(ControlType type, JsonObject fields, List<string> actions)
    {
        if (!Layout.Contains(type)) return true;
        var hasText = fields.ContainsKey("title") || fields.ContainsKey("description") || fields.ContainsKey("value");
        return hasText || actions.Any(action => action != AppAction.Ambient);
    }

    private static string Clip(string text) => text.Length > MaxText ? text[..MaxText] + "…" : text;

    private static CacheRequest Build()
    {
        var request = new CacheRequest { TreeScope = TreeScope.Element };
        AutomationProperty[] properties =
        [
            AutomationElement.ControlTypeProperty, AutomationElement.NameProperty, AutomationElement.HelpTextProperty,
            AutomationElement.IsEnabledProperty, AutomationElement.HasKeyboardFocusProperty,
            AutomationElement.IsPasswordProperty, AutomationElement.BoundingRectangleProperty,
            AutomationElement.RuntimeIdProperty, AutomationElement.IsValuePatternAvailableProperty,
            AutomationElement.IsRangeValuePatternAvailableProperty, ValuePattern.IsReadOnlyProperty,
            RangeValuePattern.ValueProperty, RangeValuePattern.IsReadOnlyProperty, SelectionItemPattern.IsSelectedProperty,
        ];
        foreach (var property in properties.Concat(AppAction.CachedProperties).Distinct()) request.Add(property);
        return request;
    }
}

/// Each app's latest `app-state`: the elements its ids name. A newer state for the app replaces it.
internal static class AppSnapshots
{
    private static readonly Dictionary<int, (string Token, List<AutomationElement> Elements)> Latest = new();

    public static string Save(int pid, List<AutomationElement> elements, Deadline deadline)
    {
        var token = Guid.NewGuid().ToString("N")[..8];
        deadline.Keep(() =>
        {
            foreach (var gone in Latest.Keys.Where(key => !Running(key)).ToList()) Latest.Remove(gone);
            Latest[pid] = (token, elements);
        });
        return token;
    }

    /// `snapshot_expired` for a state that isn't the app's latest, `element_not_found` for an id
    /// outside it or an element the app has since removed.
    public static AutomationElement Element(int pid, string snapshot, int id)
    {
        (string Token, List<AutomationElement> Elements) saved;
        lock (Deadline.Memory)
            if (!Latest.TryGetValue(pid, out saved) || saved.Token != snapshot) throw new Refusal("snapshot_expired");
        if (id >= saved.Elements.Count) throw new Refusal("element_not_found");
        var element = saved.Elements[id];
        try { _ = element.Current.ControlType; }
        catch (ElementNotAvailableException) { throw new Refusal("element_not_found"); }
        return element;
    }

    private static bool Running(int pid)
    {
        try { return !System.Diagnostics.Process.GetProcessById(pid).HasExited; }
        catch { return false; }
    }
}
