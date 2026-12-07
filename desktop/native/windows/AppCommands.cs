// Parses the app-* requests that drive one app in the background and hands each to the step that answers it.
using System.Diagnostics;
using System.Runtime.ExceptionServices;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows.Automation;

/// Where an action lands: an element of the app's latest state, or a canvas pixel.
internal abstract record Aim
{
    public sealed record Element(string Snapshot, int Id) : Aim;
    public sealed record Pixel(double X, double Y) : Aim;
}

internal enum AppMouseButton { Left, Right, Middle }

internal enum AppScrollDirection { Up, Down, Left, Right }

internal static class AppCommands
{
    public static readonly HashSet<string> Names =
    [
        "app-list", "app-resolve", "app-state", "app-screenshot", "app-click", "app-drag",
        "app-move", "app-scroll", "app-key", "app-type", "app-set-value", "app-action", "app-wait",
    ];
    private const int LongestWait = 3000;
    private const int LongestText = 20000;

    /// Every malformed field is `bad_request`, checked before the app is looked up. A UI Automation
    /// provider that throws where no step names why (it hung, or broke) is `automation_failed`, and
    /// so is an app that doesn't answer within the request's 3 s. The 3 s starts here, when the
    /// helper's one-at-a-time loop takes the request up, not when main sent it. `app-list`,
    /// `app-resolve` (its launch has its own 10 s) and `app-wait` wait on no app's thread and run
    /// in the loop.
    public static JsonObject Handle(string cmd, JsonObject request)
    {
        var deadline = Deadline.Start();
        return cmd is "app-list" or "app-resolve" or "app-wait"
            ? Reply(cmd, request, deadline)
            : Bounded(() => Reply(cmd, request, deadline), deadline);
    }

    /// A UI Automation call and PrintWindow wait on the app's thread with no timeout of their own,
    /// so a request to an app runs on a thread of its own, which the loop stops waiting for once
    /// the time is up; that thread acts on nothing after (`Deadline.BeforeActing`).
    private static JsonObject Bounded(Func<JsonObject> work, Deadline deadline)
    {
        JsonObject? reply = null;
        ExceptionDispatchInfo? thrown = null;
        var worker = new Thread(() =>
        {
            try { reply = work(); }
            catch (Exception error) { thrown = ExceptionDispatchInfo.Capture(error); }
        }) { IsBackground = true };
        worker.Start();
        if (!worker.Join(deadline.Answer)) return Failure("automation_failed");
        thrown?.Throw();
        return reply!;
    }

    private static JsonObject Reply(string cmd, JsonObject request, Deadline deadline)
    {
        try { return Answer(cmd, new Fields(request), deadline); }
        catch (Refusal refusal) { return Failure(refusal.Code); }
        catch (ElementNotAvailableException) { return Failure("element_not_found"); }
        // ElementNotEnabledException is an InvalidOperationException.
        catch (Exception error) when (error is InvalidOperationException
            or System.Runtime.InteropServices.COMException or TimeoutException)
        {
            return Failure("automation_failed");
        }
    }

    private static void Wait(int milliseconds)
    {
        // Thread.Sleep can round to an earlier OS tick; the contract waits at least this long.
        var elapsed = Stopwatch.StartNew();
        while (elapsed.Elapsed.TotalMilliseconds < milliseconds)
            Thread.Sleep(Math.Max(1, (int)Math.Ceiling(milliseconds - elapsed.Elapsed.TotalMilliseconds)));
    }

    private static JsonObject Answer(string cmd, Fields fields, Deadline deadline)
    {
        switch (cmd)
        {
            case "app-list": return Apps.List();
            case "app-resolve":
                var name = fields.OptionalString("name");
                var bundleId = fields.OptionalString("bundle_id");
                if ((name is null) == (bundleId is null)) throw Fields.Bad;
                return Apps.Resolve(name, bundleId, fields.Flag("launch"));
            case "app-wait":
                // The reader pauses here; key events keep flowing from the hook thread.
                Wait(fields.Int("ms", 1, LongestWait));
                return new JsonObject { ["ok"] = true };
        }
        var pid = fields.Int("pid", 1, int.MaxValue);
        var window = fields.OptionalLong("window");
        if (fields.OptionalString("expected_bundle_id") is string expected)
        {
            using var app = AppTarget.App(pid);
            if (!string.Equals(app.ProcessName + ".exe", expected, StringComparison.OrdinalIgnoreCase))
                throw new Refusal("app_changed");
        }
        switch (cmd)
        {
            case "app-state": return AppState.Read(pid, window, fields.Flag("menus"), deadline);
            case "app-screenshot": return AppScreenshot.Take(pid, window);
            case "app-click":
                var clicks = fields.OptionalLong("clicks") ?? 1;
                if (clicks is < 1 or > 3) throw Fields.Bad;
                return AppInput.Click(pid, window, fields.ReadAim(), fields.Button(), (int)clicks, deadline);
            case "app-drag":
                return AppPointer.Drag(pid, window, fields.Point("from"), fields.Point("to"), fields.Button(), deadline);
            case "app-move": return AppPointer.Move(pid, window, fields.ReadAim(), deadline);
            case "app-scroll":
                var direction = fields.String("direction") switch
                {
                    "up" => AppScrollDirection.Up,
                    "down" => AppScrollDirection.Down,
                    "left" => AppScrollDirection.Left,
                    "right" => AppScrollDirection.Right,
                    _ => throw Fields.Bad,
                };
                var amount = fields.OptionalLong("amount") ?? 3;
                if (amount is < 1 or > 50) throw Fields.Bad;
                return AppPointer.Scroll(pid, window, fields.ReadAim(), direction, (int)amount, deadline);
            case "app-key":
                var combo = KeyCombo.Parse(fields.String("key")) ?? throw new Refusal("unknown_key");
                if (!combo.ReachesBackground) throw new Refusal("modifiers_unsupported");
                return KeyCombo.Press(pid, combo, deadline);
            case "app-type":
                var text = fields.String("text");
                if (text.Length > LongestText) throw Fields.Bad;
                return AppInput.Type(pid, text, fields.Has("element") ? fields.ReadAim() : null, deadline);
            case "app-set-value": return AppInput.SetValue(pid, fields.ReadElementAim(), fields.Value(), deadline);
            case "app-action": return AppInput.Action(pid, fields.ReadElementAim(), fields.String("action"), deadline);
            default: return Failure("unknown_command");
        }
    }

    public static JsonObject Failure(string error) => new() { ["ok"] = false, ["error"] = error };

    /// A done action and how it was done: `ax`, `ax_press` or `events`.
    public static JsonObject Via(string via) => new() { ["ok"] = true, ["via"] = via };
}

/// Typed reads of a request's fields; a missing or wrong one throws `bad_request`.
internal sealed class Fields(JsonObject request)
{
    public static Refusal Bad => new("bad_request");

    public bool Has(string name) => request.ContainsKey(name);

    public string String(string name) =>
        request[name] is JsonValue value && value.GetValueKind() == JsonValueKind.String
            && value.GetValue<string>() is { Length: > 0 } text
            ? text
            : throw Bad;

    public string? OptionalString(string name) => Has(name) ? String(name) : null;

    public double Number(string name) =>
        request[name] is JsonValue value && value.GetValueKind() == JsonValueKind.Number
            ? value.GetValue<double>()
            : throw Bad;

    public int Int(string name, int min, int max) => (int)Whole(name, min, max);

    public long? OptionalLong(string name) => Has(name) ? (long)Whole(name, long.MinValue, long.MaxValue) : null;

    public bool Flag(string name)
    {
        if (!Has(name)) return false;
        return request[name] is JsonValue value && value.GetValueKind() is JsonValueKind.True or JsonValueKind.False
            ? value.GetValue<bool>()
            : throw Bad;
    }

    public AppMouseButton Button() => !Has("button") ? AppMouseButton.Left : String("button") switch
    {
        "left" => AppMouseButton.Left,
        "right" => AppMouseButton.Right,
        "middle" => AppMouseButton.Middle,
        _ => throw Bad,
    };

    /// `element` with its `snapshot`, or a canvas pixel `x`, `y`; never both.
    public Aim ReadAim()
    {
        if (!Has("element")) return CanvasPoint(Number("x"), Number("y"));
        if (Has("x") || Has("y")) throw Bad;
        return ReadElementAim();
    }

    public Aim ReadElementAim() => new Aim.Element(String("snapshot"), Int("element", 0, int.MaxValue));

    public Aim Point(string name)
    {
        if (request[name] is not JsonObject point) throw Bad;
        var inner = new Fields(point);
        return CanvasPoint(inner.Number("x"), inner.Number("y"));
    }

    /// A string or a number, for `app-set-value`.
    public object Value() =>
        request["value"] is JsonValue value && value.GetValueKind() == JsonValueKind.String
            ? (object)value.GetValue<string>()
            : Number("value");

    private double Whole(string name, double min, double max)
    {
        var value = Number(name);
        if (value != Math.Floor(value) || value < min || value > max) throw Bad;
        return value;
    }

    private static Aim CanvasPoint(double x, double y)
    {
        if (x < 0 || y < 0 || x >= AppWindow.CanvasWidth || y >= AppWindow.CanvasHeight) throw Bad;
        return new Aim.Pixel(x, y);
    }
}
