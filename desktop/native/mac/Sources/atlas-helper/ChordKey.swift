// One shortcut press: down, at most one taint, then up. A changed binding cancels its held press.
import CoreGraphics
import Foundation

final class ChordKey {
    let name: String
    var chord: Chord {
        didSet { if chord != oldValue { tapInterrupted() } }
    }
    private(set) var isDown = false
    private var tainted = false

    init(name: String, chord: Chord) { self.name = name; self.chord = chord }

    @discardableResult
    func keyDown(_ event: CGEvent) -> Bool {
        let trigger = ChordTrigger.key(event.getIntegerValueField(.keyboardEventKeycode))
        guard trigger == chord.trigger else { if isDown { taint() }; return false }
        let repeated = event.getIntegerValueField(.keyboardEventAutorepeat) != 0
        if !isDown, !repeated, chord.isHeld(in: event.flags) { begin(event) }
        return isDown
    }

    func keyUp(_ event: CGEvent) {
        if chord.trigger == .key(event.getIntegerValueField(.keyboardEventKeycode)) { release(clean: !tainted, event) }
    }

    @discardableResult
    func mouse(_ event: CGEvent, down: Bool) -> Bool {
        let button = event.getIntegerValueField(.mouseEventButtonNumber)
        guard chord.trigger == .mouse(button) else { if down && isDown { taint() }; return false }
        if down, !isDown, chord.isHeld(in: event.flags) { begin(event) }
        let consumed = isDown
        if !down { release(clean: !tainted, event) }
        return consumed
    }

    func flagsChanged(_ event: CGEvent) {
        if !isDown, chord.trigger == .modifiers, chord.modifierPressed(event), chord.isHeld(in: event.flags) { begin(event) }
        else if isDown {
            if !chord.requiredHeld(in: event.flags) { release(clean: !tainted, event) }
            else if !chord.isHeld(in: event.flags) { taint() }
        }
    }

    func tapInterrupted() { release(clean: false) }

    private func begin(_ event: CGEvent) {
        isDown = true
        tainted = false
        Output.line(Clock.line(["event": "\(name).down"], at: event))
    }

    private func taint() {
        guard !tainted else { return }
        tainted = true
        Output.line(["event": "\(name).taint"])
    }

    private func release(clean: Bool, _ event: CGEvent? = nil) {
        guard isDown else { return }
        isDown = false
        tainted = false
        Output.line(Clock.line(["event": "\(name).up", "clean": clean], at: event))
    }
}
