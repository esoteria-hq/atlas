// A physical key, modifier combination or mouse button, with exact generic or sided modifiers.
import CoreGraphics
import Foundation

enum ChordTrigger: Equatable {
    case key(Int64)
    case modifiers
    case mouse(Int64)
}

struct Chord: Equatable {
    static let optionSpace = Chord(trigger: .key(49), modifiers: .maskAlternate)
    static let modifierUniverse: CGEventFlags = [.maskCommand, .maskAlternate, .maskControl, .maskShift]
    // NX_DEVICEL/R* masks from IOLLEvent.h; the aggregate flag alone cannot tell sides apart.
    private static let groups: [(String, CGEventFlags, UInt64, UInt64)] = [
        ("control", .maskControl, 0x1, 0x2000), ("option", .maskAlternate, 0x20, 0x40),
        ("shift", .maskShift, 0x2, 0x4), ("command", .maskCommand, 0x8, 0x10),
    ]
    let trigger: ChordTrigger
    let modifiers: CGEventFlags
    var sideMask: UInt64 = 0
    var sideBits: UInt64 = 0

    static func parse(_ value: Any?) -> Chord? {
        guard let value else { return .optionSpace }
        guard let object = value as? [String: Any], let names = object["modifiers"] as? [String] else { return nil }
        let supported = groups.flatMap { [$0.0, "\($0.0)_left", "\($0.0)_right"] }
        guard names.allSatisfy({ supported.contains($0) }) else { return nil }
        var chord: Chord
        switch object["kind"] as? String {
        case "modifiers":
            guard !names.isEmpty else { return nil }
            chord = Chord(trigger: .modifiers, modifiers: [])
        case "mouse":
            guard let button = integer(object["button"]), (2...7).contains(button) else { return nil }
            chord = Chord(trigger: .mouse(Int64(button)), modifiers: [])
        case nil, "key":
            guard object["kind"] == nil || object["kind"] is String,
                  let code = integer(object["keycode"]), (0...0xFFFF).contains(code) else { return nil }
            chord = Chord(trigger: .key(Int64(code)), modifiers: [])
        default: return nil
        }
        var flags: CGEventFlags = []
        for (name, flag, left, right) in groups {
            let generic = names.contains(name), l = names.contains("\(name)_left"), r = names.contains("\(name)_right")
            if generic && (l || r) { return nil }
            if generic || l || r { flags.insert(flag) }
            if l || r { chord.sideMask |= left | right; chord.sideBits |= (l ? left : 0) | (r ? right : 0) }
        }
        return Chord(trigger: chord.trigger, modifiers: flags, sideMask: chord.sideMask, sideBits: chord.sideBits)
    }

    private static func integer(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }
        return value as? Int
    }

    static func parseDictate(_ value: Any?) -> DictateKey? {
        guard let value, (value as? String) != "fn" else { return .fn }
        return parse(value).map(DictateKey.chord)
    }

    private static let modifierKeys: [Int64: (CGEventFlags, UInt64)] = [
        59: (.maskControl, 0x1), 62: (.maskControl, 0x2000),
        58: (.maskAlternate, 0x20), 61: (.maskAlternate, 0x40),
        56: (.maskShift, 0x2), 60: (.maskShift, 0x4),
        55: (.maskCommand, 0x8), 54: (.maskCommand, 0x10),
    ]

    func modifierPressed(_ event: CGEvent) -> Bool {
        guard let (flag, side) = Self.modifierKeys[event.getIntegerValueField(.keyboardEventKeycode)] else { return false }
        return modifiers.contains(flag) && event.flags.contains(flag) && event.flags.rawValue & side != 0
    }

    func isHeld(in flags: CGEventFlags) -> Bool {
        flags.intersection(Self.modifierUniverse) == modifiers && (flags.rawValue & sideMask) == sideBits
    }

    func requiredHeld(in flags: CGEventFlags) -> Bool {
        flags.isSuperset(of: modifiers) && (flags.rawValue & sideBits) == sideBits
    }
}

enum DictateKey: Equatable {
    case fn
    case chord(Chord)
}
