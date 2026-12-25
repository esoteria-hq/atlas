// Real AppInput.click and AppSnapshots over a small accessibility tree. A chat's click may press a
// parent or post the mouse; a spoken control presses the very element it named or does nothing.
import AppKit
import ApplicationServices

struct Refusal: Error { let code: String; init(_ code: String) { self.code = code } }
struct NSRunningApplication { init?(processIdentifier: pid_t) {} }
struct CGEventSource {}
enum CGMouseButton { case left, right, center }
enum CGEventType {
    case leftMouseDown, leftMouseDragged, leftMouseUp, rightMouseDown, rightMouseDragged, rightMouseUp
    case otherMouseDown, otherMouseDragged, otherMouseUp
}
final class CGEvent {
    var flags: CGEventFlags = []
    init?(keyboardEventSource: CGEventSource?, virtualKey: CGKeyCode, keyDown: Bool) {}
    func postToPid(_ pid: pid_t) {}
}
struct KeyCombo { let keycode: CGKeyCode; let flags: CGEventFlags }
enum Tree {
    struct Node { var values: [String: Any]; var actions: [String] = []; var parent: pid_t? }
    static var nodes: [pid_t: Node] = [:]
    static var pressed: [pid_t] = []
    static var posted = 0
    static var front = true
    static var answer = AXError.success
    static func id(_ element: AXUIElement) -> pid_t? {
        nodes.keys.first { CFEqual(element, AXUIElementCreateApplication($0)) }
    }
}
enum Accessibility {
    static func application(_ pid: pid_t) -> AXUIElement { AXUIElementCreateApplication(pid) }
    static func value(_ e: AXUIElement, _ name: String) -> Any? { Tree.id(e).flatMap { Tree.nodes[$0]?.values[name] } }
    static func string(_ e: AXUIElement, _ name: String) -> String? { value(e, name) as? String }
    static func element(_ e: AXUIElement, _ name: String) -> AXUIElement? {
        guard let id = Tree.id(e) else { return nil }
        if name == kAXWindowAttribute { return AXUIElementCreateApplication(1) }
        return name == kAXParentAttribute ? Tree.nodes[id]?.parent.map { AXUIElementCreateApplication($0) } : nil
    }
    static func frame(_ e: AXUIElement) -> CGRect? { CGRect(x: 0, y: 0, width: 100, height: 100) }
    static func frame(of values: [String: Any]) -> CGRect? { CGRect(x: 10, y: 10, width: 20, height: 20) }
    static func completeValues(_ e: AXUIElement, _ names: [String], unset: [String] = []) -> [String: Any]? { Tree.id(e).flatMap { Tree.nodes[$0]?.values } }
}
enum AppState { static func settable(_ e: AXUIElement, _ name: String) -> Bool { false } }
enum AppTarget { static func app(_ pid: pid_t) throws -> Int { 0 } }
enum WindowPicture { static func windowNumber(pid: pid_t, frame: CGRect, requireUnique: Bool = false) -> CGWindowID? { 17 } }
struct AppWindow {
    let element: AXUIElement, number: CGWindowID, frame: CGRect, title: String?, subrole: String?
    static func resolve(pid: pid_t, id: Int?) throws -> AppWindow { window }
    static let window = AppWindow(element: AXUIElementCreateApplication(1), number: 17,
        frame: CGRect(x: 0, y: 0, width: 100, height: 100), title: "List", subrole: nil)
    func requireFront(_ pid: pid_t) throws { if !Tree.front { throw Refusal("snapshot_expired") } }
}
enum AppPointer {
    static let source: CGEventSource? = nil
    static func place(_ aim: Aim, element: AXUIElement?, in window: AppWindow) throws -> CGPoint { .zero }
    static func click(at point: CGPoint, button: MouseButton, clicks: Int, pid: pid_t, window: AppWindow) { Tree.posted += clicks }
}
enum Typing { static func insert(_ text: String, into field: AXUIElement) -> [String: Any] { ["ok": true] } }
func AXUIElementPerformAction(_ e: AXUIElement, _ action: CFString) -> AXError {
    if let id = Tree.id(e), Tree.answer != .actionUnsupported { Tree.pressed.append(id) }
    return Tree.answer
}
func AXUIElementCopyActionNames(_ e: AXUIElement, _ names: inout CFArray?) -> AXError {
    names = (Tree.id(e).flatMap { Tree.nodes[$0]?.actions } ?? []) as CFArray
    return .success
}
func AXUIElementCopyAttributeValue(_ e: AXUIElement, _ name: CFString, _ value: inout CFTypeRef?) -> AXError {
    Tree.id(e) == nil ? .failure : .success
}
func AXUIElementCopyElementAtPosition(_ e: AXUIElement, _ x: Float, _ y: Float, _ out: inout AXUIElement?) -> AXError { .failure }
func AXUIElementSetAttributeValue(_ e: AXUIElement, _ name: CFString, _ value: CFTypeRef) -> AXError { .success }

@main
enum AppClickTests {
    static func click(_ id: pid_t, window: Int?, clicks: Int = 1, spoken: Bool = false,
        showing value: String? = nil) -> String {
        Tree.pressed = []
        Tree.posted = 0
        let element = AXUIElementCreateApplication(id)
        let snapshot = AppSnapshots.save(pid: 9, window: .window,
            elements: [ObservedElement(element, values: Tree.nodes[id]!.values)])
        let was = Tree.nodes[id]
        defer { Tree.nodes[id] = was }
        if let value { Tree.nodes[id]?.values[kAXValueAttribute] = value }
        do {
            return try AppInput.click(pid: 9, window: window, aim: .element(snapshot: snapshot, id: 0),
                button: .left, clicks: clicks, frontOnly: spoken)["via"] as? String ?? "?"
        } catch let refusal as Refusal { return refusal.code } catch { return "error" }
    }
    static func main() {
        let label: [String: Any] = [kAXRoleAttribute: "AXStaticText", kAXTitleAttribute: "Next"]
        Tree.nodes = [
            1: .init(values: [kAXRoleAttribute: kAXWindowRole, kAXTitleAttribute: "List"]),
            2: .init(values: [kAXRoleAttribute: "AXButton", kAXEnabledAttribute: true], actions: [kAXPressAction], parent: 1),
            3: .init(values: label, parent: 2),
            4: .init(values: [kAXRoleAttribute: "AXRow"], parent: 1),
            5: .init(values: [kAXRoleAttribute: "AXButton", kAXEnabledAttribute: false], actions: [kAXPressAction], parent: 1),
        ]
        for window in [nil, 17] {
            precondition(click(3, window: window) == "ax_press" && Tree.pressed == [2], "A label presses its button")
            precondition(click(4, window: window) == "events" && Tree.posted == 1, "A row takes the mouse")
            precondition(click(2, window: window, clicks: 2) == "events" && Tree.posted == 2, "So does a double-click")
        }
        for answer in [AXError.cannotComplete, .failure] {
            Tree.answer = answer
            precondition(click(2, window: 17) == "press_unconfirmed" && Tree.pressed == [2] && Tree.posted == 0,
                "A press that may have landed is never followed by the mouse")
        }
        Tree.answer = .actionUnsupported
        precondition(click(2, window: 17) == "events" && Tree.posted == 1, "One that can't have landed is")
        Tree.answer = .success
        precondition(click(2, window: nil, showing: "0:02") == "ax_press", "A running time is still that button")
        precondition(click(2, window: 17, spoken: true, showing: "0:02") == "snapshot_expired")
        precondition(click(2, window: 18) == "window_not_found" && Tree.pressed.isEmpty && Tree.posted == 0)
        precondition(click(2, window: 17, spoken: true) == "ax_press" && Tree.pressed == [2])
        for (id, code) in [(3, "element_not_found"), (4, "element_not_found"), (5, "element_not_found")] as [(pid_t, String)] {
            precondition(click(id, window: 17, spoken: true) == code && Tree.pressed.isEmpty && Tree.posted == 0,
                "A spoken control never falls back")
        }
        precondition(click(2, window: 17, clicks: 2, spoken: true) == "bad_request")
        precondition(click(2, window: nil, spoken: true) == "bad_request")
        Tree.front = false
        precondition(click(2, window: 17, spoken: true) == "snapshot_expired" && Tree.pressed.isEmpty)
        print("PASS app clicks: a chat's label, row and double-click; a spoken control's exact element, window and front")
    }
}
