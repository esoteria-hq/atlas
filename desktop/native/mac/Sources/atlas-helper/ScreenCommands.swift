// Foreground full-desktop screen-control commands (`screen-*` and `watch-screen-input`):
// full-display screenshot with Atlas window masking, global pointer/keyboard events tagged with
// `ScreenCommands.syntheticTag`, system-wide AX hit-testing, and physical user input watching.
import AppKit
import ApplicationServices
import Carbon
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

enum ScreenCommands {
    /// Magic `kCGEventSourceUserData` tag ("ATLS") stamped on every foreground event Atlas posts so
    /// `watch-screen-input` marks Atlas's own synthetic input as `synthetic: true`.
    static let syntheticTag: Int64 = 0x4154_4C53

    static let names: Set<String> = [
        "watch-screen-input",
        "screen-screenshot",
        "screen-click",
        "screen-drag",
        "screen-move",
        "screen-scroll",
        "screen-key",
        "screen-type",
        "screen-hit-test",
    ]

    private static let dragSteps = 12
    private static let longestEdge = 1400
    private static let longestText = 20_000
    private static let typedPerWindowCheck = 20
    private static let source = CGEventSource(stateID: .privateState)

    static func handle(_ cmd: String, _ request: [String: Any]) -> [String: Any] {
        do {
            return try answer(cmd, Fields(request), raw: request)
        } catch let refusal as Refusal {
            return failure(refusal.code)
        } catch {
            return failure("bad_request")
        }
    }

    private static func answer(_ cmd: String, _ fields: Fields, raw: [String: Any]) throws
        -> [String: Any]
    {
        if cmd != "watch-screen-input" { try ScreenInputWatch.shared.checkInput() }
        switch cmd {
        case "watch-screen-input":
            guard let on = raw["on"] as? NSNumber, CFGetTypeID(on) == CFBooleanGetTypeID() else {
                throw Refusal("bad_request")
            }
            return ScreenInputWatch.shared.turn(on.boolValue)
        case "screen-screenshot":
            return try screenshot(
                atlasRects: parseRects(raw["atlas_rects"]),
                atlasPid: try fields.optionalInt("atlas_pid"))
        case "screen-click":
            let point = CGPoint(x: try fields.number("x"), y: try fields.number("y"))
            let clicks = try fields.optionalInt("clicks") ?? 1
            guard (1...3).contains(clicks) else { throw Refusal("bad_request") }
            let seen = try ScreenObservation.named(fields)
            return try click(at: point, button: try fields.button(), clicks: clicks, seen: seen)
        case "screen-drag":
            let from = try parsePoint(raw["from"])
            let to = try parsePoint(raw["to"])
            try ScreenObservation.named(fields).requireSame(at: [from, to])
            return try drag(from: from, to: to, button: try fields.button())
        case "screen-move":
            let point = CGPoint(x: try fields.number("x"), y: try fields.number("y"))
            try ScreenObservation.named(fields).requireSame(at: [point])
            return try move(to: point)
        case "screen-scroll":
            let point = CGPoint(x: try fields.number("x"), y: try fields.number("y"))
            guard let direction = ScrollDirection(rawValue: try fields.string("direction")) else {
                throw Refusal("bad_request")
            }
            let amount = try fields.optionalInt("amount") ?? 3
            guard (1...50).contains(amount) else { throw Refusal("bad_request") }
            try ScreenObservation.named(fields).requireSame(at: [point])
            return try scroll(at: point, direction: direction, amount: amount)
        case "screen-key":
            guard let combo = KeyCombo.parse(try fields.string("key")) else {
                throw Refusal("unknown_key")
            }
            return try pressKey(combo, seen: ScreenObservation.named(fields))
        case "screen-type":
            let text = try fields.string("text")
            guard text.count <= longestText else { throw Refusal("bad_request") }
            return try typeText(text, seen: ScreenObservation.named(fields))
        case "screen-hit-test":
            let point = CGPoint(x: try fields.number("x"), y: try fields.number("y"))
            return try hitTest(at: point)
        default:
            return failure("unknown_command")
        }
    }

    private static func requireAccessibility() throws {
        guard AXIsProcessTrusted() else { throw Refusal("accessibility_denied") }
    }

    private static func parsePoint(_ value: Any?) throws -> CGPoint {
        guard
            let object = value as? [String: Any],
            let x = object["x"] as? NSNumber, CFGetTypeID(x) != CFBooleanGetTypeID(),
            let y = object["y"] as? NSNumber, CFGetTypeID(y) != CFBooleanGetTypeID()
        else { throw Refusal("bad_request") }
        return CGPoint(x: x.doubleValue, y: y.doubleValue)
    }

    private static func parseRects(_ value: Any?) throws -> [CGRect] {
        guard let raw = value else { return [] }
        guard let list = raw as? [[String: Any]] else { throw Refusal("bad_request") }
        return try list.map { rect in
            guard
                let x = rect["x"] as? NSNumber, CFGetTypeID(x) != CFBooleanGetTypeID(),
                let y = rect["y"] as? NSNumber, CFGetTypeID(y) != CFBooleanGetTypeID(),
                let w = rect["width"] as? NSNumber, CFGetTypeID(w) != CFBooleanGetTypeID(),
                let h = rect["height"] as? NSNumber, CFGetTypeID(h) != CFBooleanGetTypeID()
            else { throw Refusal("bad_request") }
            return CGRect(x: x.doubleValue, y: y.doubleValue, width: w.doubleValue, height: h.doubleValue)
        }
    }

    private static func screenshot(atlasRects: [CGRect], atlasPid: Int?) throws -> [String: Any] {
        ScreenObservation.latest = nil
        guard CGPreflightScreenCaptureAccess() else { throw Refusal("screen_recording_denied") }
        let seen = ScreenObservation(atlasPid: atlasPid)
        let displayId = CGMainDisplayID()
        let bounds = CGDisplayBounds(displayId)
        guard bounds.width > 0, bounds.height > 0 else { throw Refusal("capture_failed") }
        let maskedRects = exposedAtlasRects(atlasRects, atlasPid: atlasPid)
        // Keep the unmasked frame private. A timed-out capture cannot recreate
        // the file after the per-request directory has gone away.
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("atlas-screen-\(UUID().uuidString)", isDirectory: true)
        do {
            try FileManager.default.createDirectory(
                at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        } catch { throw Refusal("capture_failed") }
        defer { try? FileManager.default.removeItem(at: directory) }
        let temp = directory.appendingPathComponent("display.png")
        guard WindowPicture.screencapture(["-x", "-m", "-t", "png", temp.path]) else {
            throw Refusal("capture_failed")
        }
        try ScreenInputWatch.shared.checkInput()
        guard CGPreflightScreenCaptureAccess() else { throw Refusal("screen_recording_denied") }
        guard
            CGMainDisplayID() == displayId, CGDisplayBounds(displayId) == bounds,
            maskedRects == exposedAtlasRects(atlasRects, atlasPid: atlasPid),
            seen.sameFront, seen.samePanels,
            let imageSource = CGImageSourceCreateWithURL(temp as CFURL, nil),
            let captured = CGImageSourceCreateImageAtIndex(imageSource, 0, nil)
        else { throw Refusal("capture_failed") }

        let scale = min(1.0, Double(longestEdge) / Double(max(bounds.width, bounds.height)))
        let outWidth = max(1, Int((bounds.width * scale).rounded()))
        let outHeight = max(1, Int((bounds.height * scale).rounded()))
        guard
            let space = CGColorSpace(name: CGColorSpace.sRGB),
            let ctx = CGContext(
                data: nil, width: outWidth, height: outHeight, bitsPerComponent: 8, bytesPerRow: 0,
                space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
        else { throw Refusal("capture_failed") }
        ctx.interpolationQuality = .high
        ctx.draw(captured, in: CGRect(x: 0, y: 0, width: outWidth, height: outHeight))

        // Paint opaque exclusion masks only over exposed (unoccluded) portions of Atlas's windows
        // so Atlas pixels never leave the host without blacking out foreground apps in front of it.
        ctx.setFillColor(CGColor(red: 0.08, green: 0.08, blue: 0.1, alpha: 1.0))
        for rect in maskedRects {
            let localX = (rect.minX - bounds.minX) * scale
            let localY = (rect.minY - bounds.minY) * scale
            let localW = rect.width * scale
            let localH = rect.height * scale
            let flippedY = Double(outHeight) - localY - localH
            // Cover fractional edge pixels after display scaling.
            ctx.fill(CGRect(x: localX, y: flippedY, width: localW, height: localH).integral)
        }

        guard let masked = ctx.makeImage(), let jpeg = encodeJpeg(masked) else {
            throw Refusal("capture_failed")
        }
        ScreenObservation.latest = seen
        return [
            "ok": true,
            "observation_id": seen.id,
            "image": ["media_type": "image/jpeg", "data": jpeg.base64EncodedString()],
            "width": outWidth,
            "height": outHeight,
            "screen_bounds": wireBounds(bounds),
            "scale": scale,
            "excluded_rects": maskedRects.map(wireBounds),
        ]
    }

    private struct OnScreenWindow {
        let pid: Int
        let layer: Int
        let alpha: Double
        let bounds: CGRect
    }

    /// Computes the exposed sub-rectangles of each Atlas window by subtracting opaque non-Atlas
    /// windows that sit strictly in front of it in macOS's front-to-back window list. Fails closed
    /// (keeps the full rect) when `atlasPid` is absent or the window cannot be matched.
    private static func exposedAtlasRects(_ atlasRects: [CGRect], atlasPid: Int?) -> [CGRect] {
        guard let atlasPid, !atlasRects.isEmpty else { return atlasRects }
        guard
            let rawList = CGWindowListCopyWindowInfo(
                [.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]]
        else { return atlasRects }

        let windows: [OnScreenWindow] = rawList.compactMap { entry in
            guard
                let pid = (entry[kCGWindowOwnerPID as String] as? NSNumber)?.intValue,
                let boundsDict = entry[kCGWindowBounds as String] as? NSDictionary,
                let rect = CGRect(dictionaryRepresentation: boundsDict),
                rect.width >= 1, rect.height >= 1
            else { return nil }
            let layer = (entry[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
            let alpha = (entry[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1.0
            return OnScreenWindow(pid: pid, layer: layer, alpha: alpha, bounds: rect)
        }

        var result: [CGRect] = []
        for target in atlasRects {
            guard
                let atlasIndex = windows.firstIndex(where: { win in
                    win.pid == atlasPid && rectsMatch(win.bounds, target)
                })
            else {
                result.append(target)
                continue
            }
            if windows[atlasIndex].alpha <= 0.01 {
                continue
            }
            var pieces = [target]
            for above in windows[..<atlasIndex] {
                guard above.pid != atlasPid, above.alpha > 0.9, above.layer >= 0, above.layer < 25
                else { continue }
                pieces = pieces.flatMap { subtractRect($0, cut: above.bounds) }
                if pieces.isEmpty { break }
            }
            result.append(contentsOf: pieces)
        }
        return result
    }

    private static func rectsMatch(_ a: CGRect, _ b: CGRect) -> Bool {
        abs(a.minX - b.minX) <= 2.0
            && abs(a.minY - b.minY) <= 2.0
            && abs(a.width - b.width) <= 2.0
            && abs(a.height - b.height) <= 2.0
    }

    private static func subtractRect(_ rect: CGRect, cut: CGRect) -> [CGRect] {
        let hit = rect.intersection(cut)
        guard !hit.isNull, hit.width > 0.5, hit.height > 0.5 else { return [rect] }
        var remaining: [CGRect] = []
        if hit.minY > rect.minY {
            remaining.append(
                CGRect(x: rect.minX, y: rect.minY, width: rect.width, height: hit.minY - rect.minY))
        }
        if hit.maxY < rect.maxY {
            remaining.append(
                CGRect(x: rect.minX, y: hit.maxY, width: rect.width, height: rect.maxY - hit.maxY))
        }
        if hit.minX > rect.minX {
            remaining.append(
                CGRect(x: rect.minX, y: hit.minY, width: hit.minX - rect.minX, height: hit.height))
        }
        if hit.maxX < rect.maxX {
            remaining.append(
                CGRect(x: hit.maxX, y: hit.minY, width: rect.maxX - hit.maxX, height: hit.height))
        }
        return remaining.filter { $0.width > 0.5 && $0.height > 0.5 }
    }

    private static func encodeJpeg(_ image: CGImage) -> Data? {
        let data = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil)
        else { return nil }
        CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
        return CGImageDestinationFinalize(dest) ? (data as Data) : nil
    }

    private static func postMouse(_ type: CGEventType, at point: CGPoint, button: MouseButton, clicks: Int) throws {
        guard let event = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: point, mouseButton: button.cg)
        else { throw Refusal("input_failed") }
        event.setIntegerValueField(.mouseEventClickState, value: Int64(clicks))
        event.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
        event.post(tap: .cghidEventTap)
    }

    private static func click(
        at point: CGPoint, button: MouseButton, clicks: Int, seen: ScreenObservation
    ) throws -> [String: Any] {
        try requireAccessibility()
        try seen.requireSame(at: [point])
        let (down, _, up) = button.types
        try postMouse(.mouseMoved, at: point, button: button, clicks: 0)
        for n in 1...clicks {
            try ScreenInputWatch.shared.checkInput()
            // The first click may have opened something for the second to land in.
            if n > 1 { try seen.requireSame(at: [point]) }
            try postMouse(down, at: point, button: button, clicks: n)
            try postMouse(up, at: point, button: button, clicks: n)
        }
        return ["ok": true, "via": "events"]
    }

    private static func drag(from start: CGPoint, to end: CGPoint, button: MouseButton) throws -> [String: Any] {
        try requireAccessibility()
        let (down, dragged, up) = button.types
        try postMouse(.mouseMoved, at: start, button: button, clicks: 0)
        try ScreenInputWatch.shared.checkInput()
        try postMouse(down, at: start, button: button, clicks: 1)
        var last = start
        do {
            for step in 1...dragSteps {
                try ScreenInputWatch.shared.checkInput()
                let t = CGFloat(step) / CGFloat(dragSteps)
                let pt = CGPoint(x: start.x + (end.x - start.x) * t, y: start.y + (end.y - start.y) * t)
                try postMouse(dragged, at: pt, button: button, clicks: 1)
                last = pt
                Thread.sleep(forTimeInterval: 0.008)
            }
        } catch {
            try? postMouse(up, at: last, button: button, clicks: 1)
            throw error
        }
        try postMouse(up, at: last, button: button, clicks: 1)
        return ["ok": true, "via": "events"]
    }

    private static func move(to point: CGPoint) throws -> [String: Any] {
        try requireAccessibility()
        try postMouse(.mouseMoved, at: point, button: .left, clicks: 0)
        return ["ok": true, "via": "events"]
    }

    private static func scroll(at point: CGPoint, direction: ScrollDirection, amount: Int) throws -> [String: Any] {
        try requireAccessibility()
        try postMouse(.mouseMoved, at: point, button: .left, clicks: 0)
        let lines = Int32(amount * 3)
        let vertical = direction.isVertical ? (direction.isForward ? -lines : lines) : 0
        let horizontal = direction.isVertical ? 0 : (direction.isForward ? -lines : lines)
        guard let event = CGEvent(
            scrollWheelEvent2Source: source, units: .line, wheelCount: 2,
            wheel1: vertical, wheel2: horizontal, wheel3: 0)
        else { throw Refusal("input_failed") }
        try ScreenInputWatch.shared.checkInput()
        event.location = point
        event.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
        event.post(tap: .cghidEventTap)
        return ["ok": true, "via": "events"]
    }

    private static func pressKey(_ combo: KeyCombo, seen: ScreenObservation) throws -> [String: Any] {
        try requireAccessibility()
        if IsSecureEventInputEnabled() { throw Refusal("secure_input") }
        guard
            let down = CGEvent(keyboardEventSource: source, virtualKey: combo.keycode, keyDown: true),
            let up = CGEvent(keyboardEventSource: source, virtualKey: combo.keycode, keyDown: false)
        else { throw Refusal("input_failed") }
        down.flags = combo.flags
        up.flags = combo.flags
        down.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
        up.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
        try seen.requireSameKeyTarget()
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
        return ["ok": true, "via": "events"]
    }

    private static func typeText(_ text: String, seen: ScreenObservation) throws -> [String: Any] {
        try requireAccessibility()
        if IsSecureEventInputEnabled() { throw Refusal("secure_input") }
        try seen.requireSameKeyTarget()
        for (index, scalar) in text.unicodeScalars.enumerated() {
            try ScreenInputWatch.shared.checkInput()
            // The front app is a local read. Its window is a round trip to the app.
            if index % typedPerWindowCheck == 0 {
                try seen.requireSameFront()
            } else {
                try seen.requireSameFrontApp()
            }
            if IsSecureEventInputEnabled() { throw Refusal("secure_input") }
            var utf16 = Array(String(scalar).utf16)
            guard
                let down = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: true),
                let up = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: false)
            else { throw Refusal("input_failed") }
            down.keyboardSetUnicodeString(stringLength: utf16.count, unicodeString: &utf16)
            up.keyboardSetUnicodeString(stringLength: utf16.count, unicodeString: &utf16)
            down.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
            up.setIntegerValueField(.eventSourceUserData, value: syntheticTag)
            down.post(tap: .cghidEventTap)
            up.post(tap: .cghidEventTap)
        }
        return ["ok": true, "via": "events"]
    }

    private static func hitTest(at point: CGPoint) throws -> [String: Any] {
        try requireAccessibility()
        let systemWide = AXUIElementCreateSystemWide()
        var found: AXUIElement?
        let status = AXUIElementCopyElementAtPosition(systemWide, Float(point.x), Float(point.y), &found)
        var reply: [String: Any] = ["ok": true]
        guard status == .success, let element = found else { return reply }
        var pid: pid_t = 0
        if AXUIElementGetPid(element, &pid) == .success, pid > 0 {
            reply["pid"] = Int(pid)
            if let app = NSRunningApplication(processIdentifier: pid) {
                if let name = app.localizedName, !name.isEmpty { reply["app"] = name }
                if let bundle = app.bundleIdentifier, !bundle.isEmpty { reply["bundle_id"] = bundle }
            }
        }
        if let role = axString(element, kAXRoleAttribute) { reply["role"] = role }
        let subrole = axString(element, kAXSubroleAttribute)
        if let subrole { reply["subrole"] = subrole }
        let (title, desc) = resolveLabel(element, subrole: subrole)
        if let title { reply["title"] = title }
        if let desc { reply["description"] = desc }
        return reply
    }

    /// Reads title/description from the hit-tested element, falling back to non-password AXValue
    /// or up to two non-window ancestors so icon children inside named buttons still carry their
    /// button label (including sensitive controls like Send, Pay, or Delete).
    private static func resolveLabel(_ element: AXUIElement, subrole: String?) -> (String?, String?) {
        var title = axString(element, kAXTitleAttribute)
        var desc = axString(element, kAXDescriptionAttribute)
        if title == nil, desc == nil, subrole != "AXSecureTextField",
            let value = axString(element, kAXValueAttribute)
        {
            title = String(value.prefix(200))
        }
        var current = element
        var hops = 0
        while title == nil && desc == nil && hops < 2 {
            guard let parent = Accessibility.element(current, kAXParentAttribute),
                Accessibility.string(parent, kAXRoleAttribute) != kAXWindowRole
            else { break }
            title = axString(parent, kAXTitleAttribute)
            desc = axString(parent, kAXDescriptionAttribute)
            current = parent
            hops += 1
        }
        return (title, desc)
    }

    private static func axString(_ element: AXUIElement, _ attr: String) -> String? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attr as CFString, &value) == .success,
            let text = value as? String, !text.isEmpty
        else { return nil }
        return text
    }
}

/// Passive CGEventTap streaming `{"event": "screen.input", ...}` while foreground screen control is armed.
final class ScreenInputWatch {
    static let shared = ScreenInputWatch()
    private var tap: CFMachPort?
    private var source: CFRunLoopSource?

    // The tap runs on the main loop while typing and drags run on the serial request queue.
    // A queued "watch off" cannot reach that queue until the current input finishes.
    private let lock = NSLock()
    private var interrupted = false

    func checkInput() throws {
        lock.lock()
        defer { lock.unlock() }
        if interrupted { throw Refusal("user_aborted") }
    }

    private func setInterrupted(_ value: Bool) {
        lock.lock()
        interrupted = value
        lock.unlock()
    }

    // Read and changed on the main run loop only. Use the same distance as
    // PHYSICAL_MOVE_THRESHOLD_PX so a long native drag can yield before IPC returns.
    private var anchor: CGPoint?

    private func observePointer(_ point: CGPoint, synthetic: Bool) {
        guard !synthetic, let anchor else {
            self.anchor = point
            return
        }
        if hypot(point.x - anchor.x, point.y - anchor.y) >= 24 { setInterrupted(true) }
    }

    func turn(_ on: Bool) -> [String: Any] {
        if !on {
            stop()
            return ["ok": true]
        }
        if tap != nil { return ["ok": true] }
        guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
        let mask: CGEventMask = [
            CGEventType.mouseMoved, .leftMouseDown, .rightMouseDown, .otherMouseDown,
            .leftMouseDragged, .rightMouseDragged, .otherMouseDragged, .scrollWheel, .keyDown,
        ].reduce(0) { mask, type in mask | (1 << type.rawValue) }
        let callback: CGEventTapCallBack = { _, type, event, _ in
            let kind: String
            switch type {
            case .tapDisabledByTimeout, .tapDisabledByUserInput:
                ScreenInputWatch.shared.setInterrupted(true)
                Output.line(["event": "screen.input", "kind": "watch_lost"])
                return Unmanaged.passUnretained(event)
            case .mouseMoved: kind = "move"
            case .leftMouseDown, .rightMouseDown, .otherMouseDown: kind = "click"
            case .leftMouseDragged, .rightMouseDragged, .otherMouseDragged: kind = "drag"
            case .scrollWheel: kind = "scroll"
            case .keyDown: kind = "key"
            default: return Unmanaged.passUnretained(event)
            }
            let synthetic = event.getIntegerValueField(.eventSourceUserData) == ScreenCommands.syntheticTag
            // Atlas's own drag moves the pointer too. Without it, the user's next small
            // movement would be measured from where the drag began and look like a takeover.
            if type == .mouseMoved || synthetic && (kind == "click" || kind == "drag") {
                ScreenInputWatch.shared.observePointer(event.location, synthetic: synthetic)
            } else if !synthetic {
                ScreenInputWatch.shared.setInterrupted(true)
            }
            var line: [String: Any] = ["event": "screen.input", "kind": kind, "synthetic": synthetic]
            if kind == "move" || kind == "click" || kind == "drag" {
                line["x"] = Double(event.location.x)
                line["y"] = Double(event.location.y)
            }
            Output.line(line)
            return Unmanaged.passUnretained(event)
        }
        guard let port = CGEvent.tapCreate(
            tap: .cgSessionEventTap, place: .headInsertEventTap, options: .listenOnly,
            eventsOfInterest: mask, callback: callback, userInfo: nil)
        else { return failure("tap_refused") }
        let runLoopSource = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, port, 0)
        CFRunLoopAddSource(CFRunLoopGetMain(), runLoopSource, .commonModes)
        anchor = CGEvent(source: nil)?.location
        setInterrupted(false)
        CGEvent.tapEnable(tap: port, enable: true)
        tap = port
        source = runLoopSource
        return ["ok": true]
    }

    private func stop() {
        setInterrupted(true)
        anchor = nil
        if let port = tap { CGEvent.tapEnable(tap: port, enable: false) }
        if let src = source { CFRunLoopRemoveSource(CFRunLoopGetMain(), src, .commonModes) }
        source = nil
        tap = nil
    }
}
