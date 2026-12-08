// The app-* pointer actions on Windows: scroll through UI Automation where it can, and mouse messages posted to the window under the point.
//
// Posted messages don't move the real cursor, but a control's mouse-down handler may activate
// its app. Native EDIT selections avoid those handlers, and Button dragging is refused.
// Other posted gestures remain sent, not confirmed (`via: "events"`).
using System.Text.Json.Nodes;
using System.Windows.Automation;
using ScreenPoint = System.Windows.Point;

internal static class AppPointer
{
    private const int DragSteps = 12;
    private const double StepOfVisible = 0.1;
    private const int ScrollAreaAncestors = 12;
    private const int ChildDepth = 32;

    private readonly record struct Messages(uint Down, uint Up, uint Double, int Held);

    /// Where posted mouse messages land: a window, the point in its client pixels, and the point on
    /// the screen as that window's app counts pixels (a DPI-unaware app's are scaled).
    private readonly record struct Target(IntPtr Window, int ClientX, int ClientY, int ScreenX, int ScreenY);

    private static Messages For(AppMouseButton button) => button switch
    {
        AppMouseButton.Right => new(AppWin32.WM_RBUTTONDOWN, AppWin32.WM_RBUTTONUP, AppWin32.WM_RBUTTONDBLCLK, AppWin32.MK_RBUTTON),
        AppMouseButton.Middle => new(AppWin32.WM_MBUTTONDOWN, AppWin32.WM_MBUTTONUP, AppWin32.WM_MBUTTONDBLCLK, AppWin32.MK_MBUTTON),
        _ => new(AppWin32.WM_LBUTTONDOWN, AppWin32.WM_LBUTTONUP, AppWin32.WM_LBUTTONDBLCLK, AppWin32.MK_LBUTTON),
    };

    /// Down at `from`, moves, up at `to`, all to the window under `from`, as mouse capture would send them.
    public static JsonObject Drag(int pid, long? id, Aim from, Aim to, AppMouseButton button, Deadline deadline)
    {
        AppTarget.App(pid);
        var window = AppWindow.Resolve(pid, id);
        var start = Place(from, AppInput.Element(pid, from), window);
        var end = Place(to, AppInput.Element(pid, to), window);
        var field = AppInput.Hit(window, start);
        if (field is not null && AppEdit.Handle(pid, field) is not null)
        {
            if (button != AppMouseButton.Left || !field.Current.BoundingRectangle.Contains(end))
                throw new Refusal("input_failed");
            AppEdit.Select(pid, field, start, end, 1, deadline);
            AppMemory.RememberUsed(pid, field, deadline);
            return AppCommands.Via("ax");
        }
        if (field?.Current.ControlType == ControlType.Button) throw new Refusal("input_failed");
        var messages = For(button);
        var down = Locate(window, start, null);
        deadline.BeforeActing();
        Post(AppWin32.WM_MOUSEMOVE, 0, down);
        Post(messages.Down, messages.Held, down);
        for (var step = 1; step <= DragSteps; step++)
        {
            var t = (double)step / DragSteps;
            var point = new ScreenPoint(start.X + (end.X - start.X) * t, start.Y + (end.Y - start.Y) * t);
            Post(AppWin32.WM_MOUSEMOVE, messages.Held, Locate(window, point, down.Window));
        }
        Post(messages.Up, 0, Locate(window, end, down.Window));
        return AppCommands.Via("events");
    }

    /// Hover: the app is told the pointer is there; the real cursor stays where the user left it.
    public static JsonObject Move(int pid, long? id, Aim aim, Deadline deadline)
    {
        AppTarget.App(pid);
        var window = AppWindow.Resolve(pid, id);
        var point = Place(aim, AppInput.Element(pid, aim), window);
        deadline.BeforeActing();
        Post(AppWin32.WM_MOUSEMOVE, 0, Locate(window, point, null));
        return AppCommands.Via("events");
    }

    /// `amount` steps in `direction` in the scroll area under the aim (or holding it): its scroll
    /// position set through UI Automation's scroll pattern, else a scroll wheel posted.
    public static JsonObject Scroll(int pid, long? id, Aim aim, AppScrollDirection direction, int amount, Deadline deadline)
    {
        AppTarget.App(pid);
        var window = AppWindow.Resolve(pid, id);
        var target = AppInput.Element(pid, aim);
        var point = Place(aim, target, window);
        var under = target ?? AppInput.Hit(window, point);
        if (ScrollArea(pid, under, direction) is { } area)
        {
            if (area.Native)
            {
                AppEditScroll.Scroll(pid, area.Element, direction, amount, deadline);
                return AppCommands.Via("ax");
            }
            if (Scrolled(area.Element, direction, amount, deadline)) return AppCommands.Via("ax");
        }
        if (under is not null && AppEdit.Handle(pid, under) is not null)
            throw new Refusal("input_failed");
        var at = Locate(window, point, null);
        var notches = amount * AppWin32.WHEEL_DELTA;
        var delta = direction is AppScrollDirection.Up or AppScrollDirection.Right ? notches : -notches;
        var wheel = Vertical(direction) ? AppWin32.WM_MOUSEWHEEL : AppWin32.WM_MOUSEHWHEEL;
        deadline.BeforeActing();
        // A wheel message carries the point in screen pixels, not the window's client pixels.
        return AppWin32.PostMessage(at.Window, wheel, AppWin32.Pack(0, delta), AppWin32.Pack(at.ScreenX, at.ScreenY))
            ? AppCommands.Via("events")
            : throw new Refusal("input_failed");
    }

    /// `clicks` clicks of `button`, the second a double click, as Windows itself would send them.
    public static void Click(AppWindow window, ScreenPoint point, AppMouseButton button, int clicks, Deadline deadline)
    {
        var target = Locate(window, point, null);
        var messages = For(button);
        deadline.BeforeActing();
        Post(AppWin32.WM_MOUSEMOVE, 0, target);
        for (var click = 1; click <= clicks; click++)
        {
            Post(click == 2 ? messages.Double : messages.Down, messages.Held, target);
            Post(messages.Up, 0, target);
        }
    }

    /// The screen point an aim lands on: the canvas pixel, or the element's centre.
    public static ScreenPoint Place(Aim aim, AutomationElement? element, AppWindow window)
    {
        if (aim is Aim.Pixel pixel) return window.Point(pixel.X, pixel.Y) ?? throw new Refusal("outside_window");
        var frame = element?.Current.BoundingRectangle ?? System.Windows.Rect.Empty;
        if (frame.IsEmpty) throw new Refusal("element_offscreen");
        var centre = new ScreenPoint(frame.X + frame.Width / 2, frame.Y + frame.Height / 2);
        return window.Contains(centre) ? centre : throw new Refusal("element_offscreen");
    }

    private static Target Locate(AppWindow window, ScreenPoint point, IntPtr? fixedWindow)
    {
        var previous = AppWin32.SetThreadDpiAwarenessContext(AppWin32.GetWindowDpiAwarenessContext(window.Handle));
        try
        {
            var screen = new Win32.POINT { x = (int)Math.Floor(point.X), y = (int)Math.Floor(point.Y) };
            AppWin32.PhysicalToLogicalPointForPerMonitorDPI(window.Handle, ref screen);
            var target = fixedWindow ?? Deepest(window.Handle, screen);
            var client = screen;
            AppWin32.ScreenToClient(target, ref client);
            return new Target(target, client.x, client.y, screen.x, screen.y);
        }
        finally { AppWin32.SetThreadDpiAwarenessContext(previous); }
    }

    private static IntPtr Deepest(IntPtr top, Win32.POINT screen)
    {
        var target = top;
        for (var depth = 0; depth < ChildDepth; depth++)
        {
            var client = screen;
            AppWin32.ScreenToClient(target, ref client);
            var child = AppWin32.ChildWindowFromPointEx(
                target, client, AppWin32.CWP_SKIPINVISIBLE | AppWin32.CWP_SKIPTRANSPARENT);
            if (child == IntPtr.Zero || child == target) break;
            target = child;
        }
        return target;
    }

    private static void Post(uint message, int keys, Target at) =>
        AppWin32.PostMessage(at.Window, message, (IntPtr)keys, AppWin32.Pack(at.ClientX, at.ClientY));

    private static bool Vertical(AppScrollDirection direction) =>
        direction is AppScrollDirection.Up or AppScrollDirection.Down;

    private static (AutomationElement Element, bool Native)? ScrollArea(
        int pid, AutomationElement? element, AppScrollDirection direction)
    {
        var current = element;
        for (var hop = 0; hop <= ScrollAreaAncestors && current is not null; hop++)
        {
            if (AppEdit.Handle(pid, current) is not null)
            {
                if (AppEditScroll.Available(pid, current, direction)) return (current, true);
            }
            else if (current.TryGetCurrentPattern(ScrollPattern.Pattern, out var found) && found is ScrollPattern scroll
                && (Vertical(direction) ? scroll.Current.VerticallyScrollable : scroll.Current.HorizontallyScrollable))
                return (current, false);
            current = TreeWalker.ControlViewWalker.GetParent(current);
        }
        return null;
    }

    /// Scroll percents run 0 to 100 over the hidden extent; each step is a tenth of the visible size.
    private static bool Scrolled(AutomationElement area, AppScrollDirection direction, int amount, Deadline deadline)
    {
        try
        {
            var scroll = (ScrollPattern)area.GetCurrentPattern(ScrollPattern.Pattern);
            var vertical = Vertical(direction);
            var shown = vertical ? scroll.Current.VerticalViewSize : scroll.Current.HorizontalViewSize;
            var at = vertical ? scroll.Current.VerticalScrollPercent : scroll.Current.HorizontalScrollPercent;
            if (shown >= 100) return true;
            var step = shown * StepOfVisible * amount / (100 - shown) * 100;
            var forward = direction is AppScrollDirection.Down or AppScrollDirection.Right;
            var next = Math.Clamp(at + (forward ? step : -step), 0, 100);
            deadline.BeforeActing();
            if (vertical) scroll.SetScrollPercent(ScrollPattern.NoScroll, next);
            else scroll.SetScrollPercent(next, ScrollPattern.NoScroll);
            return true;
        }
        catch (InvalidOperationException) { return false; }
    }
}
