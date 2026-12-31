// Exercise the production Windows chord parser, physical modifier/scan-code matching, and PE GUI subsystem check.
using System.Buffers.Binary;
using System.IO;
using System.Text.Json.Nodes;

static Chord? Read(string text) => Chord.Parse(JsonNode.Parse(text), Chord.AltShiftSpace);
static void Check(bool value, string reason) { if (!value) throw new Exception(reason); }

static List<JsonObject> CaptureKeyTap(Action run)
{
    var original = Console.Out;
    using var buffer = new StringWriter();
    Console.SetOut(buffer);
    try { run(); }
    finally { Console.SetOut(original); }
    var events = new List<JsonObject>();
    foreach (var line in buffer.ToString().Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
    {
        if (JsonNode.Parse(line) is JsonObject obj) events.Add(obj);
    }
    return events;
}

static byte[] MakePe(
    ushort magic,
    ushort subsystem,
    int peOffset = 0x80,
    ushort? optionalHeaderSize = null,
    bool validDos = true,
    bool validPe = true,
    int? totalLength = null)
{
    var optSize = optionalHeaderSize ?? (ushort)(magic == 0x020B ? 240 : 224);
    var length = totalLength ?? (int)Math.Max((long)peOffset + 24 + optSize, 64);
    var bytes = new byte[length];
    if (validDos && length >= 2)
    {
        bytes[0] = (byte)'M';
        bytes[1] = (byte)'Z';
    }
    if (length >= 64) BinaryPrimitives.WriteInt32LittleEndian(bytes.AsSpan(60), peOffset);
    if (peOffset >= 0 && (long)peOffset + 24 <= length)
    {
        if (validPe)
        {
            bytes[peOffset] = (byte)'P';
            bytes[peOffset + 1] = (byte)'E';
        }
        BinaryPrimitives.WriteUInt16LittleEndian(bytes.AsSpan(peOffset + 20), optSize);
    }
    if (peOffset >= 0 && (long)peOffset + 24 + 2 <= length)
        BinaryPrimitives.WriteUInt16LittleEndian(bytes.AsSpan(peOffset + 24), magic);
    if (peOffset >= 0 && (long)peOffset + 24 + 70 <= length)
        BinaryPrimitives.WriteUInt16LittleEndian(bytes.AsSpan(peOffset + 24 + 68), subsystem);
    return bytes;
}

static bool IsGuiBytes(byte[] bytes)
{
    using var stream = new MemoryStream(bytes);
    return ExecutableSubsystem.IsGuiExecutable(stream);
}

var sided = Read("""{"kind":"modifiers","modifiers":["option_left","shift_right"]}""");
Check(sided is not null && sided.ModifiersHeld(4 | 32), "left Alt + right Shift must match");
Check(sided is not null && !sided.ModifiersHeld(8 | 32), "right Alt must not match left Alt");
Check(sided is not null && !sided.ModifiersHeld(4 | 8 | 32), "both Alts must not match left-only Alt");
Check(Read("""{"kind":"modifiers","modifiers":["option","option_left"]}""") is null, "mixed generic/sided modifiers must be refused");
Check(Read("""{"kind":"modifiers","modifiers":[]}""") is null, "empty modifier-only shortcut must be refused");
var physical = Read("""{"keycode":68,"scan_code":32,"extended":false,"modifiers":["option"]}""");
Check(physical is not null && physical.KeyMatches(new Win32.KBDLLHOOKSTRUCT { vkCode = 70, scanCode = 32 }), "physical position must work across logical layouts");
Check(physical is not null && !physical.KeyMatches(new Win32.KBDLLHOOKSTRUCT { vkCode = 68, scanCode = 33 }), "matching logical key at another position must not match");
Check(physical is not null && !physical.KeyMatches(new Win32.KBDLLHOOKSTRUCT { vkCode = 68, scanCode = 32, flags = 1 }), "extended scan codes must remain distinct");
Check(Read("""{"kind":"mouse","button":2,"modifiers":[]}""")?.Kind == Trigger.Mouse, "middle button must bind");
Check(Read("""{"kind":"mouse","button":5,"modifiers":[]}""") is null, "unsupported Windows mouse button must be refused");
Check(Chord.ModifierBit(Win32.VK_SHIFT, 54, 0) == 32, "right Shift scan must resolve its side");
Check(Chord.ModifierBit(Win32.VK_CONTROL, 29, 1) == 2, "extended Control scan must resolve right Ctrl");

var rightCtrl = new Win32.KBDLLHOOKSTRUCT { vkCode = Win32.VK_RCONTROL, scanCode = 29, flags = 1 };
var rightCtrlClick = CaptureKeyTap(() =>
{
    KeyTap.ApplyKey(rightCtrl, 2, down: true, up: false);
    KeyTap.ApplyMouse(button: -1, down: true, up: false);
    KeyTap.ApplyKey(rightCtrl, 2, down: false, up: true);
});
Check(rightCtrlClick.Count == 3, "Right Ctrl + click must emit down, taint, and up");
Check(rightCtrlClick[0]["event"]?.GetValue<string>() == "dictate.down", "Right Ctrl down must begin dictate");
Check(rightCtrlClick[1]["event"]?.GetValue<string>() == "dictate.taint", "Mouse down while holding default Right Ctrl must taint dictate");
Check(rightCtrlClick[2]["event"]?.GetValue<string>() == "dictate.up", "Right Ctrl up must end dictate");
Check(rightCtrlClick[2]["clean"]?.GetValue<bool>() == false, "Right Ctrl + click must end dictate unclean");

var rightCtrlClean = CaptureKeyTap(() =>
{
    KeyTap.ApplyKey(rightCtrl, 2, down: true, up: false);
    KeyTap.ApplyKey(rightCtrl, 2, down: false, up: true);
});
Check(rightCtrlClean.Count == 2, "Clean Right Ctrl tap must emit down and up");
Check(rightCtrlClean[1]["event"]?.GetValue<string>() == "dictate.up", "Clean Right Ctrl up must end dictate");
Check(rightCtrlClean[1]["clean"]?.GetValue<bool>() == true, "Clean Right Ctrl tap must stay clean");

Check(IsGuiBytes(MakePe(0x010B, 2)), "PE32 GUI executable must match");
Check(IsGuiBytes(MakePe(0x020B, 2)), "PE32+ GUI executable must match");
Check(!IsGuiBytes(MakePe(0x010B, 3)), "PE32 CUI executable must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 3)), "PE32+ CUI executable must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 1)), "Native subsystem executable must be rejected");
Check(!IsGuiBytes(MakePe(0x0107, 2)), "Unknown optional header magic must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, validDos: false)), "Missing MZ signature must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, validPe: false)), "Missing PE signature must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, optionalHeaderSize: 68)), "Short optional header must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, optionalHeaderSize: 240, totalLength: 0x80 + 24 + 70)), "Truncated optional header must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, peOffset: -1, totalLength: 256)), "Negative PE offset must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2, peOffset: int.MaxValue, totalLength: 256)), "Overflowing PE offset must be rejected");
Check(!IsGuiBytes([]), "Empty file must be rejected");
Check(!IsGuiBytes(new byte[63]), "Truncated DOS header must be rejected");
Check(!IsGuiBytes(MakePe(0x020B, 2)[..100]), "Truncated PE header must be rejected");
using (var shifted = new MemoryStream(MakePe(0x020B, 2)))
{
    shifted.Position = 16;
    Check(ExecutableSubsystem.IsGuiExecutable(shifted), "Stream check must seek back to start");
}
Check(
    !ExecutableSubsystem.IsGuiExecutable(Path.Combine(Path.GetTempPath(), "atlas-missing-" + Guid.NewGuid() + ".exe")),
    "Missing file path must return false");
var tempPe = Path.Combine(Path.GetTempPath(), "atlas-pe-check-" + Guid.NewGuid() + ".exe");
try
{
    File.WriteAllBytes(tempPe, MakePe(0x020B, 2));
    Check(ExecutableSubsystem.IsGuiExecutable(tempPe), "GUI PE file on disk must match");
    File.WriteAllBytes(tempPe, MakePe(0x020B, 3));
    Check(!ExecutableSubsystem.IsGuiExecutable(tempPe), "CUI PE file on disk must be rejected");
}
finally
{
    if (File.Exists(tempPe)) File.Delete(tempPe);
}
if (OperatingSystem.IsWindows())
{
    var calc = Path.Combine(Environment.SystemDirectory, "calc.exe");
    var powercfg = Path.Combine(Environment.SystemDirectory, "powercfg.exe");
    var rundll32 = Path.Combine(Environment.SystemDirectory, "rundll32.exe");
    if (File.Exists(calc)) Check(ExecutableSubsystem.IsGuiExecutable(calc), "calc.exe must be a GUI executable");
    if (File.Exists(powercfg)) Check(!ExecutableSubsystem.IsGuiExecutable(powercfg), "powercfg.exe must be rejected as a console tool");
    if (File.Exists(rundll32)) Check(ExecutableSubsystem.IsGuiExecutable(rundll32), "rundll32.exe must be a GUI executable");
}
Console.WriteLine("PASS Windows helper models: shortcuts, physical scan codes, mouse limits, and PE GUI subsystem; OS hooks not run");
