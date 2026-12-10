// atlas-helper (Windows): JSON-lines requests on stdin, replies on stdout, per desktop/native/contract.md.
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

// The app writes and reads UTF-8. The console's own encoding is the PC's OEM code page (437 in
// the US), which reads an em dash as "ΓÇö"; setting the console's instead would change it for
// every program sharing that console.
var utf8 = new UTF8Encoding(false);
Console.SetIn(new StreamReader(Console.OpenStandardInput(), utf8));
Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), utf8) { AutoFlush = true });
Console.SetError(new StreamWriter(Console.OpenStandardError(), utf8) { AutoFlush = true });

if (args.Length > 0)
{
    try
    {
        if (args[0] == "record" && (args.Length == 2 || args.Length == 4)) {
            var order = args.Length == 2 ? new string?[] { null } : args[2] == "--microphones" ? AudioInputs.Parse(args[3]) : null;
            if (order is null) { MeetingOutput.EmitErr("invalid microphone order"); Environment.Exit(2); }
            Environment.Exit(Recorder.Run(args[1], order));
        }
        else if (args[0] == "mic-holder" && args.Length == 1) MeetingOutput.Emit(MicHolder.Find() ?? "");
        else if (args[0] == "browser-url" && args.Length == 1) MeetingOutput.Emit(BrowserRoom.Read());
        else { MeetingOutput.EmitErr("usage: record <audioPath> | mic-holder"); Environment.Exit(2); }
    }
    catch (Exception error) { MeetingOutput.EmitErr(error.Message); Environment.Exit(2); }
    return;
}
// Window frames, pictures and clicks in physical pixels; main turns them into Electron's points.
Win32.SetProcessDpiAwarenessContext(Win32.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);

static bool OptionalNonEmptyString(JsonNode? node, out string? value)
{
    value = null;
    if (node is null) return true;
    if (node is JsonValue v && v.TryGetValue<string>(out var text) && text.Length > 0)
    {
        value = text;
        return true;
    }
    return false;
}

static JsonObject Failure(string error) => new() { ["ok"] = false, ["error"] = error };

static JsonObject Handle(string line)
{
    try
    {
        if (JsonNode.Parse(line) is not JsonObject request || request["cmd"] is not JsonValue value
            || !value.TryGetValue<string>(out var cmd)) return Failure("bad_request");
        switch (cmd)
        {
            case "ping": return new JsonObject { ["ok"] = true, ["platform"] = "windows" };
            case "audio-inputs": return AudioInputs.Reply();
            case "keys-suspend":
                return request["on"] is JsonValue state && state.TryGetValue<bool>(out var on) ? KeyTap.Suspend(on) : Failure("bad_request");
            case "keys":
                var compose = Chord.Parse(request["compose"], Chord.AltShiftSpace);
                // Absent or "fn" is Right Ctrl, Windows' Dictate key.
                var fn = request["dictate"] is null
                    || (request["dictate"] is JsonValue key && key.TryGetValue<string>(out var word) && word == "fn");
                var dictate = fn ? null : Chord.Parse(request["dictate"], Chord.AltShiftSpace);
                if (compose is null || (!fn && dictate is null)) return Failure("bad_request");
                return KeyTap.Arm(compose, dictate);
            case "insert-text":
                if (request["text"] is not JsonValue text || !text.TryGetValue<string>(out var words)
                    || words.Length == 0 || !OptionalNonEmptyString(request["target"], out var insertTarget))
                    return Failure("bad_request");
                return Typing.Insert(words, insertTarget);
            case "paste":
                if (!OptionalNonEmptyString(request["target"], out var pasteTarget)) return Failure("bad_request");
                return Typing.Paste(pasteTarget);
            case "frontmost":
                var (front, app) = Front.Foreground();
                if (app is null) return Failure("no_frontmost_app");
                var reply = new JsonObject { ["ok"] = true, ["app"] = Front.AppName(app), ["pid"] = app.Id };
                if (Front.Frame(front) is { } frame)
                    reply["window_bounds"] = new JsonObject
                    {
                        ["x"] = frame.Left, ["y"] = frame.Top,
                        ["width"] = frame.Right - frame.Left, ["height"] = frame.Bottom - frame.Top,
                    };
                return reply;
            case "clock": return new JsonObject { ["ok"] = true, ["now_ns"] = Clock.NowNs() };
            case "secure-input": return new JsonObject { ["ok"] = true, ["enabled"] = Front.FocusIsPassword() };
            case "screen-reader": return new JsonObject { ["ok"] = true, ["on"] = ScreenReader.On() };
            case "permissions":
                var asked = request["request"];
                if (asked is not null && (asked is not JsonValue ask || !ask.TryGetValue<string>(out var grant)
                        || grant is not ("accessibility" or "input_monitoring" or "screen_recording")))
                    return Failure("bad_request");
                // Windows asks for none of the three.
                return new JsonObject
                {
                    ["ok"] = true, ["accessibility"] = true, ["input_monitoring"] = true, ["screen_recording"] = true,
                };
            case "capture":
                var blocked = Blocklist.Parse(request["blocked"]);
                if (blocked is null || !OptionalNonEmptyString(request["expected_app"], out var expectedApp))
                    return Failure("bad_request");
                return Capture.Take(blocked, expectedApp);
            case "capture-selection":
                if (request["target"] is not JsonValue selNode || !selNode.TryGetValue<string>(out var selTarget)
                    || selTarget.Length == 0)
                    return Failure("bad_request");
                return Capture.Selection(selTarget);
            case "window-text":
                var never = Blocklist.Parse(request["blocked"]);
                int? reading = null;
                if (request["pid"] is { } named)
                {
                    if (named is not JsonValue number || !number.TryGetValue<int>(out var pid)) return Failure("bad_request");
                    reading = pid;
                }
                return never is null ? Failure("bad_request") : WindowText.Read(reading, never);
            case "watch-focus":
                return request["on"] is JsonValue watch && watch.TryGetValue<bool>(out var watching)
                    ? FocusWatch.Turn(watching)
                    : Failure("bad_request");
            case var driving when AppCommands.Names.Contains(driving): return AppCommands.Handle(driving, request);
            case var screen when ScreenCommands.Names.Contains(screen): return ScreenCommands.Handle(screen, request);
            default: return Failure("unknown_command");
        }
    }
    catch (JsonException)
    {
        return Failure("bad_request");
    }
}

string? line;
while ((line = Console.ReadLine()) is not null) Output.Line(Handle(line));
