// Real capture, target and selection code against controlled macOS ports; no real app or clipboard access.
import AppKit
import ApplicationServices
import Carbon

struct NSRunningApplication {
    let processIdentifier: pid_t
    let localizedName: String? = "Fixture Browser"
    var bundleIdentifier: String? { Fixture.bundleId }
    // What `Browsers.isWebBrowser` (window-text's, not capture's) asks; nothing here is installed.
    let bundleURL: URL? = nil
    init?(processIdentifier: pid_t) { self.processIdentifier = processIdentifier }
}
enum NSWorkspace {
    static var shared = Workspace()
    struct Workspace {
        var frontmostApplication = NSRunningApplication(processIdentifier: 42)
        func urlsForApplications(toOpen url: URL) -> [URL] { [] }
    }
}
enum System {
    static var secureInputEnabled = false
    static func screenRecordingNow() -> Bool? {
        Fixture.freshPermissionReads += 1
        return Fixture.freshScreenRecording
    }
    static func describe(_ app: NSRunningApplication) -> [String: Any] {
        ["ok": true, "app": app.localizedName ?? "Fixture Browser", "pid": app.processIdentifier]
    }
}
enum Fixture {
    static var bundleId = "com.google.Chrome"
    static let window = AXUIElementCreateApplication(42990)
    static let field = AXUIElementCreateApplication(42991)
    static let control = AXUIElementCreateApplication(42992)
    static let page = AXUIElementCreateApplication(42993)
    static let secondPage = AXUIElementCreateApplication(42994)
    static var document: String?
    static var embedded = false
    static var missingParent = false
    static var controlLabel = "Profile"
    static var failControls = false
    static var cycle = false
    static var pageURL: URL? = URL(string: "https://example.test/selected-page")
    static var secondPageURL: URL?
    static var windowNumber: UInt32? = 1
    static var sharesFrame = false
    // Another window of the browser, seen only by the checks on windows sharing the frame.
    static let beside = AXUIElementCreateApplication(42995)
    static let besideControl = AXUIElementCreateApplication(42996)
    static let besidePage = AXUIElementCreateApplication(42997)
    static var besideLabel = "Profile"
    static var besideURL = URL(string: "https://example.test/other")
    static var besideFrame = CGRect(x: 0, y: 0, width: 100, height: 100)
    static var pictureReads = 0
    static var pictureFails = false
    static var freshScreenRecording: Bool? = true
    static var freshPermissionReads = 0
    static var selected: String? = "AX highlighted context."
    static var reads = 0
    static var duringRead: () -> Void = {}
    static var duringPicture: () -> Void = {}
    static var flags: CGEventFlags = []
}
struct FrontWindow {
    static let maxURLCharacters = 2000
    static var url = "https://example.test/selected-page"
    static var windowTitle = "Read-only selected page"
    let pictured: AXUIElement? = Fixture.window
    let frame: CGRect? = CGRect(x: 0, y: 0, width: 100, height: 100)
    var title: String? { Self.windowTitle }
    init(pid: pid_t) {}
    func tabURL() -> String? { Self.url }
}
enum Accessibility {
    static func application(_ pid: pid_t) -> AXUIElement { Fixture.field }
    static func element(_ element: AXUIElement, _ attribute: String) -> AXUIElement? {
        if attribute == kAXParentAttribute {
            if Fixture.missingParent { return nil }
            if CFEqual(element, Fixture.field), Fixture.embedded { return Fixture.page }
            return Fixture.window
        }
        return Fixture.field
    }
    static func elements(_ element: AXUIElement, _ attribute: String) -> [AXUIElement] {
        attribute == kAXWindowsAttribute ? [Fixture.window, Fixture.beside] : []
    }
    static func frame(_ element: AXUIElement) -> CGRect? { Fixture.besideFrame }
    static func string(_ element: AXUIElement, _ attribute: String) -> String? {
        if attribute == kAXRoleAttribute, CFEqual(element, Fixture.besidePage) { return "AXWebArea" }
        if attribute == kAXRoleAttribute, CFEqual(element, Fixture.besideControl) { return "AXButton" }
        if attribute == kAXRoleAttribute {
            if CFEqual(element, Fixture.page) || CFEqual(element, Fixture.secondPage) { return "AXWebArea" }
            if CFEqual(element, Fixture.control) { return "AXButton" }
            return "AXWindow"
        }
        if attribute == kAXSubroleAttribute { return "AXWebArea" }
        if attribute == kAXSelectedTextAttribute {
            Fixture.reads += 1
            Fixture.duringRead()
            return Fixture.selected
        }
        return nil
    }
    static func value(_ element: AXUIElement, _ attribute: String) -> CFTypeRef? {
        if CFEqual(element, Fixture.besidePage) { return Fixture.besideURL as CFURL? }
        if CFEqual(element, Fixture.page) || CFEqual(element, Fixture.secondPage) {
            precondition(attribute == "AXURL", "The controls scan must never request page contents")
            return (CFEqual(element, Fixture.page) ? Fixture.pageURL : Fixture.secondPageURL) as CFURL?
        }
        return nil
    }
    static func completeValues(_ element: AXUIElement, _ attributes: [String]) -> [String: Any]? {
        precondition(!CFEqual(element, Fixture.page) && !CFEqual(element, Fixture.secondPage),
            "The controls scan must never request page contents")
        if Fixture.failControls { return nil }
        if CFEqual(element, Fixture.beside) {
            return [kAXRoleAttribute: "AXWindow",
                kAXChildrenAttribute: [Fixture.besideControl, Fixture.besidePage]]
        }
        if CFEqual(element, Fixture.besideControl) {
            return [kAXRoleAttribute: "AXButton", kAXTitleAttribute: Fixture.besideLabel]
        }
        if CFEqual(element, Fixture.window), attributes.contains("AXDocument") {
            var values: [String: Any] = [kAXTitleAttribute: FrontWindow.windowTitle]
            values["AXDocument"] = Fixture.document
            return values
        }
        if CFEqual(element, Fixture.control) {
            return [kAXRoleAttribute: "AXButton", kAXTitleAttribute: Fixture.controlLabel]
        }
        var children = [Fixture.control, Fixture.page]
        if Fixture.secondPageURL != nil { children.append(Fixture.secondPage) }
        return [kAXRoleAttribute: "AXWindow",
            kAXChildrenAttribute: Fixture.cycle ? [Fixture.window] : children]
    }
}
enum CGEventSource {
    static func flagsState(_ state: CGEventSourceStateID) -> CGEventFlags { Fixture.flags }
}
func CGPreflightPostEventAccess() -> Bool { true }
func CGPreflightScreenCaptureAccess() -> Bool { true }
@discardableResult
func AXUIElementSetAttributeValue(_ element: AXUIElement, _ attribute: CFString, _ value: CFTypeRef) -> AXError {
    .success
}
enum Typing {
    static var copies = 0
    static var duringCopy: () -> Void = {}
    static func pressCommand(typing: String, fallback: CGKeyCode) {
        copies += 1
        NSPasteboard.general.put("Copied read-only highlight.")
        duringCopy()
    }
}
final class NSPasteboardItem {
    private var stored: [NSPasteboard.PasteboardType: Data] = [:]
    var types: [NSPasteboard.PasteboardType] { Array(stored.keys) }
    func data(forType type: NSPasteboard.PasteboardType) -> Data? { stored[type] }
    func setData(_ data: Data, forType type: NSPasteboard.PasteboardType) { stored[type] = data }
}
final class NSPasteboard {
    struct PasteboardType: Hashable { static let string = Self(); private let id = "string" }
    static let general = NSPasteboard()
    private(set) var changeCount = 0
    private(set) var pasteboardItems: [NSPasteboardItem]? = []
    func clearContents() { pasteboardItems = []; changeCount += 1 }
    func writeObjects(_ items: [NSPasteboardItem]) { pasteboardItems = items; changeCount += 1 }
    func string(forType type: PasteboardType) -> String? {
        pasteboardItems?.first?.data(forType: type).flatMap { String(data: $0, encoding: .utf8) }
    }
    func put(_ text: String) {
        let item = NSPasteboardItem()
        item.setData(Data(text.utf8), forType: .string)
        clearContents()
        writeObjects([item])
    }
}
enum WindowPicture {
    static func match(pid: pid_t, frame: CGRect) -> (number: UInt32, unique: Bool)? {
        Fixture.pictureReads += 1
        return Fixture.windowNumber.map { ($0, !Fixture.sharesFrame) }
    }
    static func take(_ number: UInt32) -> Data? {
        Fixture.duringPicture()
        return Fixture.pictureFails ? nil : Data([1, 2, 3])
    }
}

@main
enum CaptureContextTests {
    static func reset() {
        NSWorkspace.shared = .init()
        System.secureInputEnabled = false
        FrontWindow.url = "https://example.test/selected-page"
        FrontWindow.windowTitle = "Read-only selected page"
        Fixture.selected = "AX highlighted context."
        Fixture.bundleId = "com.google.Chrome"
        Fixture.document = nil
        Fixture.embedded = false
        Fixture.missingParent = false
        Fixture.controlLabel = "Profile"
        Fixture.failControls = false
        Fixture.cycle = false
        Fixture.pageURL = URL(string: "https://example.test/selected-page")
        Fixture.secondPageURL = nil
        Fixture.windowNumber = 1
        Fixture.sharesFrame = false
        Fixture.besideLabel = "Profile"
        Fixture.besideURL = URL(string: "https://example.test/other")
        Fixture.besideFrame = CGRect(x: 0, y: 0, width: 100, height: 100)
        Fixture.pictureReads = 0
        Fixture.pictureFails = false
        Fixture.freshScreenRecording = true
        Fixture.freshPermissionReads = 0
        Fixture.reads = 0
        Fixture.duringRead = {}
        Fixture.duringPicture = {}
        Fixture.flags = []
        Typing.copies = 0
        Typing.duringCopy = {}
        NSPasteboard.general.put("Original clipboard")
    }
    static func heldContext(blocked: Blocklist = .none) -> String {
        reset()
        Fixture.selected = nil
        Fixture.flags = .maskAlternate
        let captured = Capture.take(blocked: blocked)
        precondition(captured["selection"] == nil && captured["target"] == nil)
        precondition(Typing.copies == 0, "The held shortcut must not copy")
        guard let token = captured["selection_target"] as? String else {
            preconditionFailure("Read-only context needs a selection identity")
        }
        Fixture.flags = []
        return token
    }
    static func refused(_ reason: String, blocked: Blocklist = .none) {
        let reply = Capture.take(blocked: blocked)
        precondition(reply["no_image"] as? String == reason, "Expected \(reason), got \(reply)")
        noContext(reply)
        precondition(Fixture.reads == 0 && Typing.copies == 0 && Fixture.pictureReads == 0,
            "Refused window must never collect context")
    }
    static func noContext(_ reply: [String: Any]) {
        for field in ["title", "url", "selection", "selection_target", "target", "image", "bounds", "window_id"] {
            precondition(reply[field] == nil, "Refused window leaked \(field)")
        }
    }
    static func changingPrivacy() {
        for duringPicture in [false, true] {
            reset()
            Fixture.secondPageURL = URL(string: "https://example.test/second-page")
            let change = { Fixture.secondPageURL = URL(string: "https://accounts.google.com/signin") }
            if duringPicture { Fixture.duringPicture = change }
            else { Fixture.duringRead = change }
            let reply = Capture.take(blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
            precondition(reply["no_image"] as? String == "blocked_app",
                "A secondary page that becomes a sign-in page must be refused")
            noContext(reply)
            precondition(Fixture.pictureReads == (duringPicture ? 1 : 0),
                "A newly blocked page found after selection must not be photographed")
        }
        reset()
        Fixture.duringRead = { Fixture.controlLabel = "Incognito" }
        let privateReply = Capture.take(blocked: .none)
        precondition(privateReply["no_image"] as? String == "private_window")
        noContext(privateReply)
        precondition(Fixture.pictureReads == 0)
    }
    static func lazyPrivacy() {
        for duringRead in [false, true] {
            let token = heldContext(blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
            Fixture.secondPageURL = URL(string: "https://example.test/second-page")
            Fixture.reads = 0
            let change = { Fixture.secondPageURL = URL(string: "https://accounts.google.com/signin") }
            if duringRead { Fixture.duringRead = change }
            else { change() }
            let reply = Capture.selection(target: token)
            precondition(reply["error"] as? String == "target_changed" && reply["selection"] == nil,
                "A lazy selection must not return context from a newly blocked page")
            if !duringRead { precondition(Fixture.reads == 0 && Typing.copies == 0) }
            precondition(Target.selectionPID(for: token) == nil)
        }
        let token = heldContext()
        Fixture.controlLabel = "Incognito"
        precondition(Capture.selection(target: token)["error"] as? String == "target_changed")
        precondition(Typing.copies == 0)
    }
    static func privacyDecisions() {
        let cases: [(String, String, Bool, Bool, String?)] = [
            ("com.google.Chrome", "Public", true, true, "private_window"),
            ("com.microsoft.edgemac", "Public", true, true, "private_window"),
            ("com.apple.Safari", "Account — Private Browsing", false, true, "private_window"),
            ("com.google.Chrome", "Public", false, true, nil),
            ("com.google.Chrome", "Public", false, false, "private_window"),
            ("ORG.MOZILLA.FIREFOX", "Public", false, false, "unchecked_browser"),
            ("org.mozilla.firefoxdeveloperedition", "Public", false, false, "unchecked_browser"),
            ("org.mozilla.nightly", "Public", false, false, "unchecked_browser"),
            ("com.kagi.kagimacOS", "Public", false, false, "unchecked_browser"),
            ("com.kagi.kagimacOS.RC", "Public", false, false, "unchecked_browser"),
            ("APP.ZEN-BROWSER.ZEN", "Public", false, false, "unchecked_browser"),
            ("com.apple.Terminal", "Public", false, false, nil),
            ("com.googlecode.iterm2", "Public", false, false, nil),
            ("com.openai.chat", "Public", false, false, nil),
            ("com.apple.Terminal", "Account (Incognito)", false, false, "private_window"),
        ]
        for (bundle, title, saysPrivate, completed, expected) in cases {
            precondition(Browsers.captureRefusal(bundleId: bundle, title: title,
                saysPrivate: saysPrivate, scanCompleted: completed) == expected, bundle)
        }
        for label in ["Incognito", " InPrivate ", "PRIVATE", "Private Browsing", "Private Window"] {
            precondition(Browsers.labelsPrivate(label), label)
        }
        precondition(!Browsers.labelsPrivate("private account settings"))
    }
    static func writingDestinations() {
        for titleChange in [true, false] {
            reset()
            Fixture.document = "file:///draft-a"
            let token = Capture.take(blocked: .none)["selection_target"] as! String
            if titleChange { FrontWindow.windowTitle = "Different conversation" }
            else { Fixture.document = "file:///draft-b" }
            precondition(Target.selectionPID(for: token) == nil,
                "A reused AX window and field cannot certify a different document")
        }
        reset()
        let policy = Blocklist(apps: [], hosts: ["1password.com"])
        Fixture.document = "https://vault.1password.com/signin"
        precondition(Target.WindowContext(Fixture.window, page: true, blocked: policy) == nil)
        Fixture.document = nil
        FrontWindow.windowTitle = ""
        precondition(Target.WindowContext(Fixture.window, page: true) == nil)
        reset()
        precondition(Target.belongs(Fixture.field, to: Fixture.window, page: nil))
        Fixture.embedded = true
        precondition(!Target.belongs(Fixture.field, to: Fixture.window, page: nil))
        precondition(Target.belongs(Fixture.field, to: Fixture.window, page: FrontWindow.url))
        Fixture.pageURL = URL(string: "https://vault.1password.com/signin")
        precondition(!Target.belongs(Fixture.field, to: Fixture.window, page: nil))
        precondition(!Target.belongs(Fixture.field, to: Fixture.window, page: FrontWindow.url))
        Fixture.missingParent = true
        precondition(!Target.belongs(Fixture.field, to: Fixture.window, page: nil))
    }

    static func main() {
        reset()
        Fixture.pictureFails = true
        Fixture.freshScreenRecording = false
        precondition(Capture.take(blocked: .none)["no_image"] as? String == "screen_recording_denied",
            "A failed picture with a fresh denial must override cached granted preflight")
        for fresh: Bool? in [true, nil] {
            reset()
            Fixture.pictureFails = true
            Fixture.freshScreenRecording = fresh
            precondition(Capture.take(blocked: .none)["no_image"] as? String == "capture_failed",
                "Unrelated capture failure must not claim permission denial")
            precondition(Fixture.freshPermissionReads == 1)
        }
        writingDestinations()
        reset()
        Fixture.windowNumber = nil
        let missingWindow = Capture.take(blocked: .none)
        precondition(missingWindow["no_image"] as? String == "no_window" && missingWindow["window_id"] == nil)
        reset()
        Fixture.sharesFrame = true
        precondition(Capture.take(blocked: .none)["image"] != nil,
            "Two public browser windows at one frame keep the picture")
        for (label, page, reason) in [
            ("Incognito", "https://example.test/other", "private_window"),
            ("Profile", "https://accounts.google.com/signin", "blocked_app"),
        ] {
            reset()
            Fixture.sharesFrame = true
            Fixture.besideLabel = label
            Fixture.besideURL = URL(string: page)
            let hidden = Capture.take(blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
            precondition(hidden["no_image"] as? String == reason, "Expected \(reason), got \(hidden)")
            noContext(hidden)
            // Elsewhere on the screen it can't be the one in the picture.
            Fixture.besideFrame = CGRect(x: 300, y: 0, width: 100, height: 100)
            precondition(Capture.take(blocked: .none)["image"] != nil)
        }
        reset()
        Fixture.bundleId = "com.apple.Terminal"
        Fixture.sharesFrame = true
        Fixture.duringPicture = { Fixture.windowNumber = 42 }
        precondition(Capture.take(blocked: .none)["error"] as? String == "target_changed",
            "The other window came forward while the picture was taken")
        reset()
        Fixture.bundleId = "com.apple.Terminal"
        Fixture.sharesFrame = true
        let shared = Capture.take(blocked: .none)
        precondition(shared["image"] != nil && shared["bounds"] != nil && shared["window_id"] == nil,
            "Two windows at one frame keep the picture and name no window")
        reset()
        Fixture.duringPicture = { Fixture.sharesFrame = true }
        precondition(Capture.take(blocked: .none)["error"] as? String == "target_changed")
        reset()
        Fixture.duringPicture = { Fixture.windowNumber = 42 }
        let replaced = Capture.take(blocked: .none)
        precondition(replaced["error"] as? String == "target_changed")
        noContext(replaced)
        privacyDecisions()
        changingPrivacy()
        lazyPrivacy()
        reset()
        FrontWindow.windowTitle = "Sensitive account (Incognito)"
        refused("private_window")
        for label in ["Incognito", "InPrivate", "Private Browsing"] {
            reset()
            Fixture.controlLabel = label
            refused("private_window")
        }
        reset()
        Fixture.failControls = true
        refused("private_window")
        reset()
        Fixture.cycle = true
        refused("private_window")
        reset()
        Fixture.pageURL = nil
        let unplaced = BrowserControls(scanning: Fixture.window)
        precondition(unplaced.completed && !unplaced.placed,
            "Finished privacy scan and URL placement are different facts")
        precondition(Capture.take(blocked: .none)["image"] != nil, "New-tab pages need no HTTP URL")
        for bundle in ["org.mozilla.firefox", "COM.KAGI.KAGIMACOS", "com.kagi.kagimacOS.RC", "app.zen-browser.zen"] {
            reset()
            Fixture.bundleId = bundle
            refused("unchecked_browser")
            reset()
            Fixture.bundleId = bundle
            refused("unchecked_browser", blocked: Blocklist(apps: [bundle.lowercased()], hosts: []))
        }
        for bundle in ["com.apple.Terminal", "com.googlecode.iterm2", "com.openai.chat"] {
            reset()
            Fixture.bundleId = bundle
            Fixture.failControls = true
            precondition(Capture.take(blocked: .none)["image"] != nil, "Ordinary app must remain visible")
        }
        for address in [
            "https://accounts.google.com/signin", "https://accounts.google.com./signin",
            "https://team.accounts.google.com./signin",
        ] {
            reset()
            FrontWindow.url = address
            refused("blocked_app", blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
        }
        reset()
        Fixture.pageURL = URL(string: "https://accounts.google.com/signin")
        refused("blocked_app", blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
        reset()
        let longAddress = "https://" + String(repeating: "a", count: 2050) + "@accounts.google.com/signin"
        precondition(URL(string: longAddress)?.host == "accounts.google.com")
        FrontWindow.url = String(longAddress.prefix(FrontWindow.maxURLCharacters))
        Fixture.pageURL = URL(string: longAddress)
        refused("blocked_app", blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))
        reset()
        FrontWindow.url = "https://accounts.google.com.attacker.test/signin"
        precondition(Capture.take(blocked: Blocklist(apps: [], hosts: ["accounts.google.com"]))["image"] != nil,
            "Host blocking must use DNS boundaries")
        reset()
        let selected = Capture.take(blocked: .none)
        precondition(selected["selection"] as? String == "AX highlighted context.")
        precondition(selected["image"] != nil && selected["no_image"] == nil && Fixture.pictureReads == 2)
        precondition(selected["window_id"] as? Int == 1)
        precondition(Fixture.freshPermissionReads == 0, "Successful capture must not start a fresh permission check")
        precondition(selected["selection_target"] is String && selected["target"] == nil)
        let eager = selected["selection_target"] as! String
        precondition(Target.consume(eager)?.selection != nil)
        precondition(Target.consume(eager) == nil)
        let token = heldContext()
        precondition(Capture.selection(target: token)["selection"] as? String == "Copied read-only highlight.")
        precondition(Typing.copies == 1 && NSPasteboard.general.string(forType: .string) == "Original clipboard")
        precondition(Target.field(for: token) == nil, "Context must never grant insertion permission")
        precondition(Target.consume(token)?.selection != nil)
        let absent = heldContext()
        precondition(Target.consume(absent)?.selection == nil)
        reset()
        refused("blocked_app", blocked: Blocklist(apps: ["fixture"], hosts: []))
        reset()
        System.secureInputEnabled = true
        refused("secure_input")
        reset()
        Fixture.duringRead = { NSWorkspace.shared.frontmostApplication = NSRunningApplication(processIdentifier: 43) }
        precondition(Capture.take(blocked: .none)["error"] as? String == "target_changed")
        reset()
        Fixture.duringRead = { FrontWindow.url = "https://example.test/another-tab" }
        precondition(Capture.take(blocked: .none)["error"] as? String == "target_changed")
        reset()
        Fixture.duringRead = { System.secureInputEnabled = true }
        precondition(Capture.take(blocked: .none)["error"] as? String == "target_changed")
        let changed = heldContext()
        Typing.duringCopy = { FrontWindow.url = "https://example.test/another-tab" }
        precondition(Capture.selection(target: changed)["error"] as? String == "target_changed")
        print("PASS capture privacy: labels/title, incomplete scans, Firefox/Orion/Zen, terminal/ChatGPT, blocked/secure app-only replies; page text never read")
        print("PASS capture context: public picture, AX/copy selection, held/released shortcut, clipboard restore, insertion refusal and identity races")
    }
}
