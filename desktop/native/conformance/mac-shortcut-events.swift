// Native shortcut gestures are checked through their emitted JSON events, without a global tap.
import CoreGraphics
import Foundation

@main
enum ShortcutTests {
    static func equal<T: Equatable>(_ actual: T, _ expected: T) { precondition(actual == expected, "Expected \(expected), got \(actual)") }
    static func check(_ value: Bool, file: StaticString = #file, line: UInt = #line) { precondition(value, "Shortcut check failed", file: file, line: line) }
    static func main() throws {
        try testModifierOnlyEndsOnceOnFirstRelease()
        try testTypingDuringModifierOnlyHoldTaintsIt()
        try testSidedModifierRefusesWrongSide()
        try testModifierReleaseDoesNotBeginAnotherGesture()
        try testFreshGestureRejectsReleaseFirst()
        try testMouseTriggerAndRebindCancelHeldPress()
        try testRegularKeyRepeatAndModifierRelease()
        try testDownAndUpCarryTheirEventsTime()
        print("PASS native shortcut events: modifier release, taint, sides, mouse, rebind, repeat and each event's own time")
    }
    private static func event(_ flags: CGEventFlags = [], code: CGKeyCode = 49) -> CGEvent {
        let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: true)!
        event.flags = flags
        return event
    }
    private static func modifier(_ flags: CGEventFlags = [], code: CGKeyCode = 58) -> CGEvent {
        var raw = flags.rawValue
        if flags.contains(.maskAlternate), raw & 0x60 == 0 { raw |= 0x20 }
        if flags.contains(.maskShift), raw & 0x6 == 0 { raw |= 0x2 }
        if flags.contains(.maskControl), raw & 0x2001 == 0 { raw |= 0x1 }
        return event(CGEventFlags(rawValue: raw), code: code)
    }
    private static func records(_ action: () -> Void) throws -> [[String: Any]] {
        let pipe = Pipe(), original = dup(STDOUT_FILENO)
        dup2(pipe.fileHandleForWriting.fileDescriptor, STDOUT_FILENO)
        action()
        dup2(original, STDOUT_FILENO)
        close(original)
        try pipe.fileHandleForWriting.close()
        return try pipe.fileHandleForReading.readDataToEndOfFile().split(separator: 10).map {
            try JSONSerialization.jsonObject(with: Data($0)) as! [String: Any]
        }
    }
    static func testModifierOnlyEndsOnceOnFirstRelease() throws {
        let chord = Chord.parse(["kind": "modifiers", "modifiers": ["option", "shift"]])!
        let key = ChordKey(name: "compose", chord: chord)
        let heard = try records {
            key.flagsChanged(modifier(.maskAlternate))
            key.flagsChanged(modifier([.maskAlternate, .maskShift], code: 56))
            key.flagsChanged(modifier([.maskAlternate, .maskShift], code: 56))
            key.flagsChanged(modifier(.maskAlternate))
            key.flagsChanged(modifier())
        }
        equal(heard.compactMap { $0["event"] as? String }, ["compose.down", "compose.up"])
        equal(heard.last?["clean"] as? Bool, true)
    }
    static func testTypingDuringModifierOnlyHoldTaintsIt() throws {
        let key = ChordKey(name: "compose", chord: Chord.parse(["kind": "modifiers", "modifiers": ["option"]])!)
        let heard = try records {
            key.flagsChanged(modifier(.maskAlternate))
            key.keyDown(event(.maskAlternate, code: 2))
            key.flagsChanged(modifier())
        }
        equal(heard.compactMap { $0["event"] as? String }, ["compose.down", "compose.taint", "compose.up"])
        equal(heard.last?["clean"] as? Bool, false)
    }
    static func testFreshGestureRejectsReleaseFirst() throws {
        let key = ChordKey(name: "compose", chord: Chord.parse(["kind": "modifiers", "modifiers": ["option"]])!)
        let heard = try records {
            key.flagsChanged(modifier(.maskAlternate, code: 59))
            key.flagsChanged(modifier([], code: 58))
        }
        equal(heard.count, 0)
    }
    static func testModifierReleaseDoesNotBeginAnotherGesture() throws {
        let key = ChordKey(name: "compose", chord: Chord.parse(["kind": "modifiers", "modifiers": ["option"]])!)
        let heard = try records {
            key.flagsChanged(modifier([.maskControl, .maskAlternate], code: 59))
            key.flagsChanged(modifier(.maskAlternate, code: 59))
            key.flagsChanged(modifier())
        }
        equal(heard.count, 0)
    }
    static func testSidedModifierRefusesWrongSide() throws {
        let key = ChordKey(name: "compose", chord: Chord.parse(["kind": "modifiers", "modifiers": ["option_left"]])!)
        let heard = try records {
            key.flagsChanged(modifier(CGEventFlags(rawValue: CGEventFlags.maskAlternate.rawValue | 0x40), code: 61))
            key.flagsChanged(modifier())
            key.flagsChanged(modifier(CGEventFlags(rawValue: CGEventFlags.maskAlternate.rawValue | 0x20)))
            key.flagsChanged(modifier())
        }
        equal(heard.compactMap { $0["event"] as? String }, ["compose.down", "compose.up"])
    }
    static func testMouseTriggerAndRebindCancelHeldPress() throws {
        let key = ChordKey(name: "dictate", chord: Chord.parse(["kind": "mouse", "button": 2, "modifiers": []])!)
        let mouse = CGEvent(mouseEventSource: nil, mouseType: .otherMouseDown, mouseCursorPosition: .zero, mouseButton: .center)!
        mouse.flags = []
        let heard = try records {
            check(key.mouse(mouse, down: true))
            key.chord = .optionSpace
            check(!key.mouse(mouse, down: false))
        }
        equal(heard.compactMap { $0["event"] as? String }, ["dictate.down", "dictate.up"])
        equal(heard.last?["clean"] as? Bool, false)
    }
    static func testRegularKeyRepeatAndModifierRelease() throws {
        let key = ChordKey(name: "compose", chord: .optionSpace)
        let repeated = event(.maskAlternate); repeated.setIntegerValueField(.keyboardEventAutorepeat, value: 1)
        let heard = try records {
            check(key.keyDown(event(.maskAlternate)))
            check(key.keyDown(repeated))
            key.flagsChanged(modifier())
            key.keyUp(event())
        }
        equal(heard.compactMap { $0["event"] as? String }, ["compose.down", "compose.up"])
        equal(heard.last?["clean"] as? Bool, true)
    }
    static func testDownAndUpCarryTheirEventsTime() throws {
        let key = ChordKey(name: "compose", chord: .optionSpace)
        let down = event(.maskAlternate); down.timestamp = 86_400_123_456_789
        let up = event(); up.timestamp = 86_400_223_456_789
        let unstamped = event(.maskAlternate); unstamped.timestamp = 0
        let heard = try records {
            check(key.keyDown(down))
            key.keyUp(up)
            check(key.keyDown(unstamped))
            key.tapInterrupted()
        }
        equal(heard.compactMap { $0["event"] as? String }, ["compose.down", "compose.up", "compose.down", "compose.up"])
        equal((heard[0]["at_ns"] as? NSNumber)?.uint64Value, 86_400_123_456_789)
        equal((heard[1]["at_ns"] as? NSNumber)?.uint64Value, 86_400_223_456_789)
        check(heard[2]["at_ns"] == nil)
        check(heard[3]["at_ns"] == nil)
    }
}
