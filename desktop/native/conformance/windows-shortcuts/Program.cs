// Exercise the production Windows chord parser and physical modifier/scan-code matching.
using System.Text.Json.Nodes;

static Chord? Read(string text) => Chord.Parse(JsonNode.Parse(text), Chord.AltShiftSpace);
static void Check(bool value, string reason) { if (!value) throw new Exception(reason); }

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
Console.WriteLine("PASS Windows shortcut model: parser, sides, physical scan codes and mouse limits; OS hooks not run");
