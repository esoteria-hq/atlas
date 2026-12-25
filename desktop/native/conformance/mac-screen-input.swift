// The real full-screen control commands and their input watch, against a stand-in window server,
// two apps and an event tap that hears every event at once. Nothing is posted or pictured.
import AppKit
import ApplicationServices
import Carbon

struct NSRunningApplication { let processIdentifier: pid_t; var localizedName: String? { nil }; var bundleIdentifier: String? { nil }
  init(_ p: pid_t) { processIdentifier = p }; init?(processIdentifier: pid_t) { self.processIdentifier = processIdentifier } }
enum NSWorkspace { static var shared = W(); struct W { var frontmostApplication: NSRunningApplication? { World.front.map { NSRunningApplication($0) } } } }
struct Refusal: Error { let code: String; init(_ c: String) { code = c } }
struct KeyCombo { let keycode: CGKeyCode; let flags: CGEventFlags; static func parse(_ s: String) -> KeyCombo? { KeyCombo(keycode: 36, flags: []) } }
enum Accessibility {
  static func application(_ p: pid_t) -> AXUIElement { AXUIElementCreateApplication(p) }
  static func value(_ e: AXUIElement, _ a: String) -> Any? { nil }
  static func string(_ e: AXUIElement, _ a: String) -> String? { nil }
  static func element(_ e: AXUIElement, _ a: String) -> AXUIElement? { World.windowReads += 1; return World.focusedWindow(e) }
}
enum WindowPicture { static func screencapture(_ arguments: [String]) -> Bool { true } }
enum AppWindow { static let canvas = CGSize(width: 1280, height: 800) }
func CGImageSourceCreateWithURL(_ url: Any, _ options: Any?) -> Int? { 1 }
func CGImageSourceCreateImageAtIndex(_ source: Int, _ index: Int, _ options: Any?) -> CGImage? {
  CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)?.makeImage() }
enum World {
  /// The window each app says has the keys, by the app's pid.
  static func focusedWindow(_ app: AXUIElement) -> AXUIElement? {
    for (pid, window) in focused where CFEqual(app, AXUIElementCreateApplication(pid)) { return AXUIElementCreateApplication(window) }
    return nil }
  static var front: pid_t? = 10
  static var focused: [pid_t: Int32] = [10: 101, 20: 201]
  static var windows: [[String: Any]] = []
  static var landed: [String] = []
  static var windowReads = 0
  static var afterEvent: () -> Void = {}
  static var duringCapture: () -> Void = {}
  static var tap: CGEventTapCallBack?
  static func window(_ n: Int, pid: Int, _ r: CGRect, layer: Int = 0, alpha: Double = 1) -> [String: Any] {
    ["kCGWindowNumber": NSNumber(value: n), "kCGWindowOwnerPID": NSNumber(value: pid), "kCGWindowLayer": NSNumber(value: layer), "kCGWindowAlpha": NSNumber(value: alpha),
     "kCGWindowBounds": NSDictionary(dictionary: ["X": Double(r.minX), "Y": Double(r.minY), "Width": Double(r.width), "Height": Double(r.height)])]
  }
  static func deliver(_ e: CGEvent) { _ = tap?(0, e.type, e, nil); landed.append("\(front ?? 0):\(e.type)\(e.text)"); afterEvent() }
}
// These take and return just what macOS's own do, so on a Mac they stand in for them.
func CGWindowListCopyWindowInfo(_ o: CGWindowListOption, _ w: CGWindowID) -> CFArray? { World.windows as CFArray }
func AXIsProcessTrusted() -> Bool { true }
func AXUIElementCopyElementAtPosition(_ e: AXUIElement, _ x: Float, _ y: Float, _ out: inout AXUIElement?) -> AXError { .failure }
func CGPreflightScreenCaptureAccess() -> Bool { World.duringCapture(); return true }
func CGMainDisplayID() -> UInt32 { 1 }
func CGDisplayBounds(_ d: UInt32) -> CGRect { CGRect(x: 0, y: 0, width: 1440, height: 900) }
enum CGEventType: UInt32 { case mouseMoved = 5, leftMouseDown = 1, leftMouseUp = 2, rightMouseDown = 3, rightMouseUp = 4, leftMouseDragged = 6, rightMouseDragged = 7, keyDown = 10, keyUp = 11, scrollWheel = 22, otherMouseDown = 25, otherMouseUp = 26, otherMouseDragged = 27, tapDisabledByTimeout = 60, tapDisabledByUserInput = 61 }
enum CGMouseButton { case left, right, center }
enum CGEventField { case eventSourceUserData, mouseEventClickState }
enum CGEventTapLocation { case cghidEventTap, cgSessionEventTap }
enum CGEventTapPlacement { case headInsertEventTap }
enum CGEventTapOptions { case listenOnly }
enum CGScrollEventUnit { case line }
typealias CGEventMask = UInt64
typealias CGEventTapCallBack = (Int, CGEventType, CGEvent, UnsafeMutableRawPointer?) -> Unmanaged<CGEvent>?
struct CGEventSource { init?(stateID: CGEventSourceStateID) {} }
final class CFMachPort {}; final class CFRunLoopSource {}; enum CFRunLoopMode { case commonModes }
let kCFAllocatorDefault = 0
func CFMachPortCreateRunLoopSource(_ a: Int, _ p: CFMachPort, _ i: Int) -> CFRunLoopSource { CFRunLoopSource() }
func CFRunLoopGetMain() -> Int { 0 }
func CFRunLoopAddSource(_ l: Int, _ s: CFRunLoopSource, _ m: CFRunLoopMode) {}
func CFRunLoopRemoveSource(_ l: Int, _ s: CFRunLoopSource, _ m: CFRunLoopMode) {}
final class CGEvent {
  let type: CGEventType; var location = CGPoint(x: 10, y: 10); var flags: CGEventFlags = []; var user: Int64 = 0; var text = ""
  init(_ t: CGEventType, _ p: CGPoint) { type = t; location = p }
  init?(source: CGEventSource?) { type = .mouseMoved }
  init?(mouseEventSource: CGEventSource?, mouseType: CGEventType, mouseCursorPosition: CGPoint, mouseButton: CGMouseButton) { type = mouseType; location = mouseCursorPosition }
  init?(keyboardEventSource: CGEventSource?, virtualKey: CGKeyCode, keyDown: Bool) { type = keyDown ? .keyDown : .keyUp }
  init?(scrollWheelEvent2Source: CGEventSource?, units: CGScrollEventUnit, wheelCount: Int, wheel1: Int32, wheel2: Int32, wheel3: Int32) { type = .scrollWheel }
  func setIntegerValueField(_ f: CGEventField, value: Int64) { if f == .eventSourceUserData { user = value } }
  func getIntegerValueField(_ f: CGEventField) -> Int64 { user }
  func keyboardSetUnicodeString(stringLength: Int, unicodeString: inout [UInt16]) { text = String(decoding: unicodeString, as: UTF16.self) }
  func post(tap: CGEventTapLocation) { World.deliver(self) }
  static func tapCreate(tap: CGEventTapLocation, place: CGEventTapPlacement, options: CGEventTapOptions, eventsOfInterest: CGEventMask, callback: @escaping CGEventTapCallBack, userInfo: UnsafeMutableRawPointer?) -> CFMachPort? { World.tap = callback; return CFMachPort() }
  static func tapEnable(tap: CFMachPort, enable: Bool) { if !enable { World.tap = nil } }
}
func AXUIElementCopyAttributeValue(_ e: AXUIElement, _ a: CFString, _ v: inout CFTypeRef?) -> AXError { .failure }

@main
enum ScreenInputTests {
  static func main() {
    var failed = 0
    func check(_ ok: Bool, _ what: String) { FileHandle.standardError.write(Data("\(ok ? "PASS" : "FAIL") \(what)\n".utf8)); if !ok { failed += 1 } }
    let notes = World.window(1, pid: 10, CGRect(x: 0, y: 0, width: 1000, height: 800))
    let slack = World.window(2, pid: 20, CGRect(x: 0, y: 0, width: 1000, height: 800))
    let dock = World.window(3, pid: 30, CGRect(x: 0, y: 0, width: 1440, height: 900), layer: 20)
    let atlas = World.window(4, pid: 99, CGRect(x: 1100, y: 0, width: 300, height: 300))
    func ask(_ cmd: String, _ f: [String: Any] = [:]) -> [String: Any] { ScreenCommands.handle(cmd, f) }
    func code(_ r: [String: Any]) -> String { r["ok"] as? Bool == true ? "ok" : r["error"] as? String ?? "?" }
    func n(_ v: Double) -> NSNumber { NSNumber(value: v) }
    func reset() { World.front = 10; World.focused = [10: 101, 20: 201]; World.windows = [dock, notes, slack, atlas]; World.landed = []; World.afterEvent = {}; World.duringCapture = {}
      _ = ask("watch-screen-input", ["on": NSNumber(value: false)]); check(code(ask("watch-screen-input", ["on": NSNumber(value: true)])) == "ok", "watch") }
    func look() -> String { ask("screen-screenshot", ["atlas_pid": n(99)])["observation_id"] as? String ?? "none" }
    func hand(_ x: Double, _ y: Double) { _ = World.tap?(0, .mouseMoved, CGEvent(.mouseMoved, CGPoint(x: x, y: y)), nil) }
    func at(_ id: String, _ x: Double = 500, _ y: Double = 400) -> [String: Any] { ["observation_id": id, "x": n(x), "y": n(y)] }
    func pt(_ x: Double, _ y: Double) -> [String: Any] { ["x": n(x), "y": n(y)] }

    reset(); var id = look()
    check(id != "none", "a look names itself")
    check(code(ask("screen-drag", ["observation_id": id, "from": pt(200, 200), "to": pt(500, 400)])) == "ok", "drag")
    hand(501, 400)
    check(code(ask("screen-click", at(id))) == "ok", "a 1 px nudge after a drag leaves control on")
    hand(530, 400)
    check(code(ask("screen-click", at(id))) == "user_aborted", "a real 30 px movement still takes over")

    reset(); id = look()
    check(code(ask("screen-type", ["observation_id": id, "text": "hi"])) == "ok" && World.landed == ["10:keyDownh", "10:keyUph", "10:keyDowni", "10:keyUpi"], "typing reaches the app that was seen")
    World.front = 20; World.landed = []
    check(code(ask("screen-type", ["observation_id": id, "text": "draft"])) == "target_changed" && World.landed.isEmpty, "another app in front gets no text")
    check(code(ask("screen-key", ["observation_id": id, "key": "return"])) == "target_changed" && World.landed.isEmpty, "another app in front gets no key")
    reset(); id = look(); World.focused[10] = 102
    check(code(ask("screen-key", ["observation_id": id, "key": "return"])) == "target_changed" && World.landed.isEmpty, "another window of the app gets no key")
    let spotlight = World.window(7, pid: 60, CGRect(x: 400, y: 200, width: 600, height: 60), layer: 23)
    for (cmd, f) in [("screen-type", ["text": "draft"]), ("screen-key", ["key": "return"])] {
      reset(); World.windows = [spotlight, dock, notes, slack]; id = look()
      let grown = World.window(7, pid: 60, CGRect(x: 400, y: 200, width: 600, height: 500), layer: 23)
      World.windows = [grown, dock, notes, slack]
      check(code(ask(cmd, f.merging(["observation_id": id]) { a, _ in a })) == "ok", "\(cmd) reaches a panel that only grew")
      World.windows = [dock, notes, slack]; World.landed = []
      check(code(ask(cmd, f.merging(["observation_id": id]) { a, _ in a })) == "target_changed" && World.landed.isEmpty, "\(cmd) doesn't fall through a panel that closed")
      reset(); id = look(); World.windows = [spotlight, dock, notes, slack]
      check(code(ask(cmd, f.merging(["observation_id": id]) { a, _ in a })) == "target_changed" && World.landed.isEmpty, "\(cmd) doesn't go to a panel that opened") }
    reset(); World.focused = [:]; id = look(); World.landed = []
    check(code(ask("screen-key", ["observation_id": id, "key": "a"])) == "ok", "an app that names no focused window still gets keys")
    World.windows = [dock, World.window(12, pid: 10, CGRect(x: 0, y: 0, width: 500, height: 500)), notes, slack]; World.landed = []
    check(code(ask("screen-key", ["observation_id": id, "key": "a"])) == "target_changed" && World.landed.isEmpty, "but not once another of its windows is on top")
    reset(); id = look()
    World.afterEvent = { if World.landed.count == 4 { World.front = 20 } }
    check(code(ask("screen-type", ["observation_id": id, "text": "draft"])) == "target_changed" && World.landed.count == 4 && !World.landed.contains { $0.hasPrefix("20") }, "an app fronted mid-text gets none of the rest")
    reset(); id = look()
    World.afterEvent = { if World.landed.count == 10 { World.focused[10] = 102 } }
    check(code(ask("screen-type", ["observation_id": id, "text": String(repeating: "a", count: 100)])) == "target_changed" && World.landed.count == 40, "a window changed mid-text stops it at the next check")
    reset(); id = look(); World.windowReads = 0
    check(code(ask("screen-type", ["observation_id": id, "text": String(repeating: "a", count: 2000)])) == "ok" && World.windowReads == 101, "2,000 characters cost 101 window reads")

    reset(); id = look(); World.windows = [dock, slack, notes, atlas]
    for (cmd, f) in [("screen-click", at(id)), ("screen-move", at(id)), ("screen-scroll", at(id).merging(["direction": "down"]) { a, _ in a }), ("screen-drag", ["observation_id": id, "from": pt(1200, 700), "to": pt(500, 400)])] {
      check(code(ask(cmd, f)) == "target_changed" && World.landed.isEmpty, "\(cmd) stops when another window covers the point") }
    reset(); id = look(); World.front = 99; World.windows = [dock, atlas, notes, slack]
    check(code(ask("screen-click", at(id))) == "ok", "a click still lands after its card was approved in Atlas")
    check(code(ask("screen-key", ["observation_id": id, "key": "a"])) == "target_changed", "a key doesn't go to Atlas")
    reset(); id = look(); World.windows = [dock, notes, slack, atlas, World.window(9, pid: 40, CGRect(x: 490, y: 390, width: 20, height: 20), layer: 2147483630)]
    check(code(ask("screen-click", at(id))) == "ok", "the drawn cursor isn't a window")
    reset(); id = look(); World.windows = [World.window(8, pid: 50, CGRect(x: 1000, y: 0, width: 400, height: 90), layer: 25), dock, notes, slack, atlas]
    check(code(ask("screen-click", at(id))) == "ok", "a notification elsewhere doesn't matter")

    reset(); id = look()
    World.afterEvent = { if World.landed.last?.contains("leftMouseUp") == true { World.windows = [dock, slack, notes, atlas] } }
    check(code(ask("screen-click", at(id).merging(["clicks": n(2)]) { a, _ in a })) == "target_changed" && World.landed.filter { $0.contains("Down") }.count == 1, "a second click doesn't land in what the first opened")
    reset(); id = look(); let newer = look()
    check(code(ask("screen-click", at(id))) == "target_changed" && code(ask("screen-click", at(newer))) == "ok", "only the newest look counts")
    check(code(ask("screen-key", ["key": "a"])) == "bad_request", "input must name a look")
    var calls = 0; World.duringCapture = { calls += 1; if calls == 2 { World.front = 20 } }
    check(code(ask("screen-screenshot", ["atlas_pid": n(99)])) == "capture_failed", "an app fronted during the picture spoils it")
    World.duringCapture = {}; World.front = 10
    calls = 0; World.duringCapture = { calls += 1; if calls == 2 { World.windows = [spotlight, dock, notes, slack] } }
    check(code(ask("screen-screenshot", ["atlas_pid": n(99)])) == "capture_failed", "a panel that opened during the picture spoils it")
    World.duringCapture = {}; World.windows = [dock, notes, slack, atlas]
    check(code(ask("screen-click", at(newer))) == "target_changed", "a failed look leaves none to act on")
    if failed > 0 { exit(1) }
    print("PASS screen input: a look's app, window, panels and point, typing, repeated clicks, a drag and a takeover")
  }
}
