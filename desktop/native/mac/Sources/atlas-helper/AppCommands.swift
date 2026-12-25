// Parses the app-* requests that drive one app in the background and hands each to the step that answers it.
import Foundation

enum AppCommands {
    static let names: Set<String> = [
        "app-list", "app-resolve", "app-state", "app-screenshot", "app-focus", "app-click", "app-drag",
        "app-move", "app-scroll", "app-scroll-front", "app-key", "app-type", "app-set-value", "app-action", "app-wait",
    ]
    static let longestWait = 3000
    private static let longestText = 20000

    /// Every malformed field is `bad_request`, checked before the app is looked up.
    static func handle(_ cmd: String, _ request: [String: Any]) -> [String: Any] {
        do {
            return try answer(cmd, Fields(request))
        } catch let refusal as Refusal {
            return failure(refusal.code)
        } catch {
            return failure("bad_request")
        }
    }

    /// How long an `app-wait` line pauses the requests before it is answered, or nil for any other line.
    static func wait(_ line: String) -> TimeInterval? {
        guard
            let request = request(line), request["cmd"] as? String == "app-wait",
            let ms = try? Fields(request).int("ms", in: 1...longestWait)
        else { return nil }
        return TimeInterval(ms) / 1000
    }

    private static func request(_ line: String) -> [String: Any]? {
        (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any]
    }

    private static func answer(_ cmd: String, _ fields: Fields) throws -> [String: Any] {
        switch cmd {
        case "app-list": return Apps.list()
        case "app-resolve":
            let name = try fields.optionalString("name")
            let bundleId = try fields.optionalString("bundle_id")
            guard (name == nil) != (bundleId == nil) else { throw Refusal("bad_request") }
            return Apps.resolve(name: name, bundleId: bundleId, launch: try fields.flag("launch"))
        case "app-wait":
            _ = try fields.int("ms", in: 1...longestWait)
            return ["ok": true]
        default: break
        }
        let pid = pid_t(try fields.int("pid", in: 1...Int(Int32.max)))
        let window = try fields.optionalInt("window")
        if let expected = try fields.optionalString("expected_bundle_id") {
            _ = try AppTarget.app(pid, expectedBundleId: expected)
        }
        switch cmd {
        case "app-state":
            return try AppState.read(
                pid: pid, window: window, menus: try fields.flag("menus"),
                frontOnly: try fields.flag("front_only"))
        case "app-screenshot": return try AppScreenshot.take(pid: pid, window: window)
        case "app-focus": return try AppWindow.focus(pid: pid, id: window)
        case "app-click":
            let clicks = try fields.optionalInt("clicks") ?? 1
            guard (1...3).contains(clicks) else { throw Refusal("bad_request") }
            return try AppInput.click(
                pid: pid, window: window, aim: try fields.aim(), button: try fields.button(),
                clicks: clicks, frontOnly: try fields.flag("front_only"))
        case "app-drag":
            return try AppPointer.drag(
                pid: pid, window: window, from: try fields.point("from"),
                to: try fields.point("to"), button: try fields.button())
        case "app-move": return try AppPointer.move(pid: pid, window: window, aim: try fields.aim())
        case "app-scroll", "app-scroll-front":
            guard let direction = ScrollDirection(rawValue: try fields.string("direction")) else {
                throw Refusal("bad_request")
            }
            let amount = try fields.optionalInt("amount") ?? 3
            guard (1...50).contains(amount) else { throw Refusal("bad_request") }
            let frontOnly = try fields.flag("front_only")
            guard frontOnly == (cmd == "app-scroll-front") else { throw Refusal("bad_request") }
            if frontOnly {
                guard window != nil, fields.has("element"),
                    let expected = try fields.optionalString("expected_bundle_id"), !expected.isEmpty
                else { throw Refusal("bad_request") }
            }
            return try AppPointer.scroll(
                pid: pid, window: window, aim: try fields.aim(), direction: direction,
                amount: amount, frontOnly: frontOnly)
        case "app-key":
            guard let combo = KeyCombo.parse(try fields.string("key")) else {
                throw Refusal("unknown_key")
            }
            return try AppInput.key(pid: pid, combo: combo)
        case "app-type":
            let text = try fields.string("text")
            guard text.count <= longestText else { throw Refusal("bad_request") }
            let aim = fields.has("element") ? try fields.aim() : nil
            return try AppInput.type(pid: pid, text: text, aim: aim)
        case "app-set-value":
            return try AppInput.setValue(pid: pid, aim: try fields.elementAim(), value: try fields.value())
        case "app-action":
            return try AppInput.action(
                pid: pid, window: window, aim: try fields.elementAim(), action: try fields.string("action"))
        default: return failure("unknown_command")
        }
    }
}

/// Typed reads of a request's fields; a missing or wrong one throws `bad_request`.
struct Fields {
    let request: [String: Any]
    init(_ request: [String: Any]) { self.request = request }

    func has(_ name: String) -> Bool { request[name] != nil }

    func string(_ name: String) throws -> String {
        guard let text = request[name] as? String, !text.isEmpty else { throw Refusal("bad_request") }
        return text
    }

    func optionalString(_ name: String) throws -> String? {
        has(name) ? try string(name) : nil
    }

    func number(_ name: String) throws -> Double {
        guard let number = request[name] as? NSNumber, !isBool(number) else {
            throw Refusal("bad_request")
        }
        return number.doubleValue
    }

    func int(_ name: String, in range: ClosedRange<Int>) throws -> Int {
        let value = try number(name)
        guard value.rounded() == value, let whole = Int(exactly: value), range.contains(whole)
        else { throw Refusal("bad_request") }
        return whole
    }

    func optionalInt(_ name: String) throws -> Int? {
        has(name) ? try int(name, in: Int.min...Int.max) : nil
    }

    func flag(_ name: String) throws -> Bool {
        guard has(name) else { return false }
        guard let value = request[name] as? NSNumber, isBool(value) else { throw Refusal("bad_request") }
        return value.boolValue
    }

    func button() throws -> MouseButton {
        guard has("button") else { return .left }
        guard let button = MouseButton(rawValue: try string("button")) else { throw Refusal("bad_request") }
        return button
    }

    /// `element` with its `snapshot`, or a canvas pixel `x`, `y`; never both.
    func aim() throws -> Aim {
        if has("element") {
            guard !has("x"), !has("y") else { throw Refusal("bad_request") }
            return try elementAim()
        }
        return try canvasPoint(x: number("x"), y: number("y"))
    }

    func elementAim() throws -> Aim {
        .element(snapshot: try string("snapshot"), id: try int("element", in: 0...Int(Int32.max)))
    }

    func point(_ name: String) throws -> Aim {
        guard let object = request[name] as? [String: Any] else { throw Refusal("bad_request") }
        let inner = Fields(object)
        return try canvasPoint(x: inner.number("x"), y: inner.number("y"))
    }

    /// A string or a number, for `app-set-value`.
    func value() throws -> Any {
        if let text = request["value"] as? String { return text }
        return NSNumber(value: try number("value"))
    }

    private func canvasPoint(x: Double, y: Double) throws -> Aim {
        guard x >= 0, y >= 0, x < Double(AppWindow.canvas.width), y < Double(AppWindow.canvas.height)
        else { throw Refusal("bad_request") }
        return .point(x: x, y: y)
    }

    private func isBool(_ number: NSNumber) -> Bool {
        CFGetTypeID(number) == CFBooleanGetTypeID()
    }
}
