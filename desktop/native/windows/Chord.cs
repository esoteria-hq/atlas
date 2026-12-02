// Exact modifiers and a physical keyboard position, modifier-only combination or mouse button.
using System.Text.Json.Nodes;

internal enum Trigger { Key, Modifiers, Mouse }
internal sealed record Chord(Trigger Kind, int Code, int? Scan, bool Extended, int Groups, int SideMask, int SideBits)
{
    public static readonly Chord AltShiftSpace = new(Trigger.Key, 32, null, false, 6, 0, 0);
    private static readonly string[] Names = ["control", "option", "shift", "command"];

    public static Chord? Parse(JsonNode? value, Chord fallback)
    {
        if (value is null) return fallback;
        if (value is not JsonObject chord || chord["modifiers"] is not JsonArray names) return null;
        var held = new HashSet<string>();
        foreach (var node in names)
        {
            if (node is not JsonValue v || !v.TryGetValue<string>(out var text)
                || !Names.Any(n => text == n || text == n + "_left" || text == n + "_right")) return null;
            held.Add(text);
        }
        int groups = 0, mask = 0, bits = 0;
        for (int at = 0; at < Names.Length; at++)
        {
            var name = Names[at];
            bool generic = held.Contains(name), left = held.Contains(name + "_left"), right = held.Contains(name + "_right");
            if (generic && (left || right)) return null;
            if (generic || left || right) groups |= 1 << at;
            if (left || right) { mask |= 3 << (at * 2); bits |= ((left ? 1 : 0) | (right ? 2 : 0)) << (at * 2); }
        }
        var kind = chord["kind"];
        if (kind?.ToJsonString() == "\"modifiers\"")
            return held.Count == 0 ? null : new(Trigger.Modifiers, 0, null, false, groups, mask, bits);
        if (kind?.ToJsonString() == "\"mouse\"")
            return Integer(chord["button"]) is int button && button is >= 2 and <= 4 ? new(Trigger.Mouse, button, null, false, groups, mask, bits) : null;
        if (kind is not null && kind.ToJsonString() != "\"key\"") return null;
        if (Integer(chord["keycode"]) is not int vk || vk is < 1 or > 254) return null;
        var scan = Integer(chord["scan_code"]);
        if (chord["scan_code"] is not null && (scan is null || scan < 1 || scan > 255)) return null;
        bool extended = false;
        if (chord["extended"] is not null && (chord["extended"] is not JsonValue flag || !flag.TryGetValue<bool>(out extended))) return null;
        return new(Trigger.Key, vk, scan, extended, groups, mask, bits);
    }

    private static int? Integer(JsonNode? node) => node is JsonValue v && v.TryGetValue<int>(out var n) ? n : null;
    private static int HeldGroups(int bits)
    {
        int groups = 0;
        for (int at = 0; at < 4; at++) if ((bits & (3 << (at * 2))) != 0) groups |= 1 << at;
        return groups;
    }
    public bool ModifiersHeld(int bits) => HeldGroups(bits) == Groups && (bits & SideMask) == SideBits;
    public bool RequiredHeld(int bits) => (HeldGroups(bits) & Groups) == Groups && (bits & SideBits) == SideBits;
    public bool KeyMatches(Win32.KBDLLHOOKSTRUCT key) => Kind == Trigger.Key && (Scan is int scan
        ? key.scanCode == scan && ((key.flags & 1) != 0) == Extended : key.vkCode == Code);

    public static int ModifierBit(int vk, uint scan, uint flags) => vk switch
    {
        Win32.VK_LCONTROL => 1, Win32.VK_RCONTROL => 2,
        Win32.VK_CONTROL => (flags & 1) == 0 ? 1 : 2,
        Win32.VK_LMENU => 4, Win32.VK_RMENU => 8,
        Win32.VK_MENU => (flags & 1) == 0 ? 4 : 8,
        Win32.VK_LSHIFT => 16, Win32.VK_RSHIFT => 32,
        Win32.VK_SHIFT => scan == 54 ? 32 : 16,
        Win32.VK_LWIN => 64, Win32.VK_RWIN => 128, _ => 0,
    };
}
