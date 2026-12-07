// The app-* actions on elements on Windows: click, type, set a value, perform an action, all without fronting the app.
//
// Native EDIT text and selection messages avoid focus-changing UI Automation value providers
// and posted mouse-down handlers. Other controls retain their UI Automation actions.
using System.Globalization;
using System.Text.Json.Nodes;
using System.Windows.Automation;
using ScreenPoint = System.Windows.Point;

internal static class AppInput
{
    /// How far up from the element under a point a click looks for one it can press: a button's
    /// label or icon can be its own element.
    private const int PressableAncestors = 3;
    private const int WindowAncestors = 12;
    private const int HitDepth = 40;
    private const int HitVisited = 3000;
    private static readonly TimeSpan HitTime = TimeSpan.FromSeconds(2);
    private static readonly CacheRequest HitRequest = HitBounds();
    private static readonly Dictionary<int, AutomationElement> Used = new();

    /// A single left click an element answers is a UI Automation press (`ax_press`: Invoke, else
    /// Toggle, else Select, on it or one of its three nearest ancestors), unless it is a field;
    /// anything else is posted mouse messages (`events`). A point is hit-tested in the app's window.
    public static JsonObject Click(int pid, long? id, Aim aim, AppMouseButton button, int clicks, Deadline deadline)
    {
        AppTarget.App(pid);
        var target = Element(pid, aim);
        (AppWindow Window, ScreenPoint Point)? aimed = null;
        if (aim is Aim.Pixel)
        {
            var window = AppWindow.Resolve(pid, id);
            var point = AppPointer.Place(aim, null, window);
            aimed = (window, point);
            target = Hit(window, point);
        }
        if (clicks > 1 && button == AppMouseButton.Left && target is not null
            && target.Current.ControlType == ControlType.Button)
        {
            for (var count = 0; count < clicks; count++)
                if (Press(pid, target, button, deadline) is null) throw new Refusal("input_failed");
            RememberUsed(pid, target, deadline);
            return AppCommands.Via("ax_press");
        }
        if (clicks == 1 && target is not null && Press(pid, target, button, deadline) is { } pressed)
        {
            RememberUsed(pid, pressed, deadline);
            return AppCommands.Via("ax_press");
        }
        var clickedWindow = aimed?.Window ?? AppWindow.Resolve(pid, id);
        var clickedPoint = aimed?.Point ?? AppPointer.Place(aim, target, clickedWindow);
        if (target is not null && AppEdit.Handle(pid, target) is not null)
        {
            if (button != AppMouseButton.Left) throw new Refusal("input_failed");
            AppEdit.Select(pid, target, clickedPoint, null, clicks, deadline);
            RememberUsed(pid, target, deadline);
            return AppCommands.Via("ax");
        }
        AppPointer.Click(clickedWindow, clickedPoint, button, clicks, deadline);
        if (target is not null) RememberUsed(pid, target, deadline);
        return AppCommands.Via("events");
    }

    /// Inserts at the field's selection and reads it back: the element given, else the field the
    /// app's last click, press or app-type used, else the app's focused element.
    public static JsonObject Type(int pid, string text, Aim? aim, Deadline deadline)
    {
        AppTarget.App(pid);
        var field = (aim is null ? null : Element(pid, aim))
            ?? (LastUsed(pid) is { } used && Alive(used) ? used : null)
            ?? (AppWindow.Frontmost(pid) is { } window ? AppState.Focused(pid, window) : null)
            ?? throw new Refusal("no_focused_field");
        if (field.Current.IsPassword) throw new Refusal("secure_field");
        AppText.Insert(pid, field, text, deadline);
        RememberUsed(pid, field, deadline);
        return AppCommands.Via("ax");
    }

    /// Sets the element's whole value and reads it back: a number through its range value when it
    /// has one, else its value as text.
    public static JsonObject SetValue(int pid, Aim aim, object wanted, Deadline deadline)
    {
        AppTarget.App(pid);
        var element = Element(pid, aim) ?? throw Fields.Bad;
        if (element.Current.IsPassword) throw new Refusal("secure_field");
        try
        {
            if (wanted is double number && element.TryGetCurrentPattern(RangeValuePattern.Pattern, out var found)
                && found is RangeValuePattern range && !range.Current.IsReadOnly)
            {
                deadline.BeforeActing();
                range.SetValue(number);
                return range.Current.Value == number ? AppCommands.Via("ax") : throw new Refusal("not_confirmed");
            }
            if (!element.TryGetCurrentPattern(ValuePattern.Pattern, out var pattern) || pattern is not ValuePattern value
                || value.Current.IsReadOnly) throw new Refusal("not_settable");
            var text = wanted as string ?? Convert.ToString(wanted, CultureInfo.InvariantCulture) ?? "";
            if (AppEdit.Handle(pid, element) is { } edit)
            {
                if (!AppEdit.Write(pid, edit, text, replaceSelection: false, expected: text, deadline))
                    throw new Refusal("not_settable");
                return AppCommands.Via("ax");
            }
            deadline.BeforeActing();
            value.SetValue(text);
            return value.Current.Value == text ? AppCommands.Via("ax") : throw new Refusal("not_confirmed");
        }
        catch (Exception error) when (error is InvalidOperationException or ArgumentException)
        {
            throw new Refusal("not_settable");
        }
    }

    /// One of the actions `app-state` listed for the element, such as `Invoke` or `Expand`.
    public static JsonObject Action(int pid, Aim aim, string name, Deadline deadline)
    {
        AppTarget.App(pid);
        var element = Element(pid, aim) ?? throw Fields.Bad;
        var action = AppAction.Named(name) ?? throw new Refusal("action_unsupported");
        bool performed;
        try { performed = action.TryPerform(pid, element, deadline); }
        catch (InvalidOperationException) { throw new Refusal("action_failed"); }
        if (!performed) throw new Refusal("action_unsupported");
        if (action.Name == "Invoke") RememberUsed(pid, element, deadline);
        return AppCommands.Via("ax");
    }

    public static void RememberUsed(int pid, AutomationElement element, Deadline deadline) =>
        deadline.Keep(() => Used[pid] = element);

    private static AutomationElement? LastUsed(int pid)
    {
        lock (Deadline.Memory) return Used.GetValueOrDefault(pid);
    }

    public static AutomationElement? Element(int pid, Aim aim) =>
        aim is Aim.Element element ? AppSnapshots.Element(pid, element.Snapshot, element.Id) : null;

    /// The window app-key posts to: that of the element the app's last click, press or app-type
    /// used, else the control its thread keeps focus in, else its frontmost window.
    public static IntPtr KeyWindow(int pid)
    {
        if (LastUsed(pid) is { } used && Alive(used) && OwnWindow(used) is { } own) return own;
        var window = AppWindow.Resolve(pid, null);
        var focus = window.FocusedHandle();
        return focus != IntPtr.Zero ? focus : window.Handle;
    }

    /// The app's own element at a screen point, even in a window behind others: the smallest
    /// element holding the point, level by level down the window's tree (UI Automation's own hit
    /// test answers for whatever window is on top there).
    public static AutomationElement? Hit(AppWindow window, ScreenPoint point)
    {
        AutomationElement current;
        try { current = AutomationElement.FromHandle(window.Handle).GetUpdatedCache(HitRequest); }
        catch (ElementNotAvailableException) { return null; }
        var deadline = DateTime.UtcNow + HitTime;
        var visited = 0;
        for (var depth = 0; depth < HitDepth && DateTime.UtcNow < deadline; depth++)
        {
            AutomationElement? best = null;
            var bestArea = double.MaxValue;
            try
            {
                for (var child = TreeWalker.ControlViewWalker.GetFirstChild(current, HitRequest);
                     child is not null && visited++ < HitVisited;
                     child = TreeWalker.ControlViewWalker.GetNextSibling(child, HitRequest))
                {
                    var frame = child.Cached.BoundingRectangle;
                    if (frame.IsEmpty || !frame.Contains(point) || frame.Width * frame.Height >= bestArea) continue;
                    best = child;
                    bestArea = frame.Width * frame.Height;
                }
            }
            catch (ElementNotAvailableException) { }
            if (best is null) break;
            current = best;
        }
        return current;
    }

    private static AutomationElement? Press(int pid, AutomationElement element, AppMouseButton button, Deadline deadline)
    {
        if (button != AppMouseButton.Left || Editable(element)) return null;
        foreach (var each in Lineage(element))
        {
            foreach (var press in AppAction.Presses)
            {
                try
                {
                    if (press.TryPerform(pid, each, deadline)) return each;
                }
                catch (InvalidOperationException) { } // disabled, or the provider refused: try the next
            }
        }
        return null;
    }

    private static bool Editable(AutomationElement element)
    {
        var current = element.Current;
        if (current.IsPassword || current.ControlType == ControlType.Edit || current.ControlType == ControlType.Document)
            return true;
        return element.TryGetCurrentPattern(ValuePattern.Pattern, out var found) && found is ValuePattern value
            && !value.Current.IsReadOnly;
    }

    private static List<AutomationElement> Lineage(AutomationElement element)
    {
        var chain = new List<AutomationElement> { element };
        while (chain.Count <= PressableAncestors && TreeWalker.ControlViewWalker.GetParent(chain[^1]) is { } parent
               && parent.Current.ControlType != ControlType.Window)
            chain.Add(parent);
        return chain;
    }

    /// The nearest window handle at or above the element (a web page's or a WPF app's elements have none).
    private static IntPtr? OwnWindow(AutomationElement element)
    {
        AutomationElement? current = element;
        for (var hop = 0; hop < WindowAncestors && current is not null; hop++)
        {
            var handle = current.Current.NativeWindowHandle;
            if (handle != 0) return new IntPtr(handle);
            current = TreeWalker.RawViewWalker.GetParent(current);
        }
        return null;
    }

    private static bool Alive(AutomationElement element)
    {
        try { return element.Current.ProcessId > 0; }
        catch (ElementNotAvailableException) { return false; }
    }

    private static CacheRequest HitBounds()
    {
        var request = new CacheRequest { TreeScope = TreeScope.Element };
        request.Add(AutomationElement.BoundingRectangleProperty);
        return request;
    }
}
