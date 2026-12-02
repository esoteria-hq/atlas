// The global event tap consumes configured key/mouse triggers, passing modifiers and fn through.
import ApplicationServices
import Foundation
import IOKit.hid

private func keyTapCallback(
    proxy _: CGEventTapProxy,
    type: CGEventType,
    event: CGEvent,
    refcon: UnsafeMutableRawPointer?
) -> Unmanaged<CGEvent>? {
    if let refcon {
        if Unmanaged<KeyTap>.fromOpaque(refcon).takeUnretainedValue().handle(type: type, event: event) { return nil }
    }
    return Unmanaged.passUnretained(event)
}

final class KeyTap {
    static let shared = KeyTap()

    /// A modifier held with fn means fn is being used as a modifier, not to dictate.
    private static let spoilingModifiers: CGEventFlags = [
        .maskCommand, .maskAlternate, .maskControl, .maskShift,
    ]

    private static let eventsOfInterest: CGEventMask = [
        CGEventType.flagsChanged, .keyDown, .keyUp, .leftMouseDown, .rightMouseDown,
        .otherMouseDown, .otherMouseUp,
    ].reduce(0) { mask, type in mask | (1 << type.rawValue) }

    private var tap: CFMachPort?
    private let composeKey = ChordKey(name: "compose", chord: .optionSpace)
    /// Dictate's chord when the rep chose one; nil while Dictate is fn.
    private var dictateKey: ChordKey?
    private var fnDown = false
    private var tainted = false
    private var suspended = false
    private var swallowedKeys: Set<Int64> = []
    private var swallowedButtons: Set<Int64> = []

    /// Arms the tap once; a later `keys` only re-binds the chords (a press in progress on a key
    /// that changed ends unclean).
    func arm(compose chord: Chord, dictate: DictateKey) -> [String: Any] {
        composeKey.chord = chord
        switch dictate {
        case .fn:
            if dictateKey != nil { dictateKey?.tapInterrupted() }
            dictateKey = nil
        case .chord(let dictateChord):
            if fnDown { release(clean: false) }
            if let dictateKey { dictateKey.chord = dictateChord }
            else { dictateKey = ChordKey(name: "dictate", chord: dictateChord) }
        }
        if tap != nil { return ["ok": true] }
        guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
        guard let port = CGEvent.tapCreate(
            tap: .cgSessionEventTap,
            place: .headInsertEventTap,
            options: .defaultTap,
            eventsOfInterest: Self.eventsOfInterest,
            callback: keyTapCallback,
            userInfo: Unmanaged.passUnretained(self).toOpaque()
        ) else {
            // A keyboard tap needs Input Monitoring as well as Accessibility.
            if IOHIDCheckAccess(kIOHIDRequestTypeListenEvent) != kIOHIDAccessTypeGranted {
                return failure("input_monitoring_denied")
            }
            return failure("tap_refused")
        }
        tap = port
        let source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, port, 0)
        CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        CGEvent.tapEnable(tap: port, enable: true)
        return ["ok": true]
    }

    func suspend(_ on: Bool) {
        suspended = on
        if fnDown { release(clean: false) }
        composeKey.tapInterrupted()
        dictateKey?.tapInterrupted()
    }

    fileprivate func handle(type: CGEventType, event: CGEvent) -> Bool {
        let code = event.getIntegerValueField(.keyboardEventKeycode)
        let button = event.getIntegerValueField(.mouseEventButtonNumber)
        // A swallowed down must have a swallowed up even if a modifier was released first.
        if type == .keyUp, swallowedKeys.remove(code) != nil {
            composeKey.keyUp(event); dictateKey?.keyUp(event); return true
        }
        if type == .otherMouseUp, swallowedButtons.remove(button) != nil {
            composeKey.mouse(event, down: false); dictateKey?.mouse(event, down: false); return true
        }
        if suspended && type != .tapDisabledByTimeout && type != .tapDisabledByUserInput { return false }
        switch type {
        case .tapDisabledByTimeout, .tapDisabledByUserInput:
            // macOS disables a slow tap and some secure-input transitions; re-arm, and give up
            // on a half-seen press since the key's state across the gap is unknown.
            if let tap { CGEvent.tapEnable(tap: tap, enable: true) }
            if fnDown { release(clean: false) }
            composeKey.tapInterrupted()
            dictateKey?.tapInterrupted()
        case .flagsChanged:
            composeKey.flagsChanged(event)
            if let dictateKey {
                dictateKey.flagsChanged(event)
                return false
            }
            let flags = event.flags
            let isDown = flags.contains(.maskSecondaryFn)
            if isDown, !fnDown {
                fnDown = true
                tainted = false
                Output.line(Clock.line(["event": "dictate.down"], at: event))
            } else if !isDown, fnDown {
                release(clean: !tainted, event)
            }
            // Checked after the down branch so fn pressed while ⌘ is already held taints at once.
            if fnDown, !flags.intersection(Self.spoilingModifiers).isEmpty { taint() }
        case .keyDown:
            // Apple keyboards raise the fn flag around arrow and F-row keys: every fn+arrow
            // starts like a hold, and this taint is what stops it opening the mic.
            if fnDown { taint() }
            let compose = composeKey.keyDown(event)
            let dictate = dictateKey?.keyDown(event) ?? false
            if compose || dictate || swallowedKeys.contains(code) { swallowedKeys.insert(code); return true }
        case .keyUp:
            composeKey.keyUp(event)
            dictateKey?.keyUp(event)
        case .leftMouseDown, .rightMouseDown, .otherMouseDown:
            let compose = composeKey.mouse(event, down: true)
            let dictate = dictateKey?.mouse(event, down: true) ?? false
            if compose || dictate { swallowedButtons.insert(button); return true }
            let location = event.location
            Output.line(["event": "click", "x": Double(location.x), "y": Double(location.y)])
        default:
            break
        }
        return false
    }

    private func taint() {
        guard !tainted else { return }
        tainted = true
        Output.line(["event": "dictate.taint"])
    }

    private func release(clean: Bool, _ event: CGEvent? = nil) {
        fnDown = false
        tainted = false
        Output.line(Clock.line(["event": "dictate.up", "clean": clean], at: event))
    }
}
