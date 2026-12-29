// A writing capture never invokes Compose's picture, selection or keyboard paths.
import AppKit
import ApplicationServices
import CryptoKit

enum Writing {
    // These commands run off the main thread, as each reads the app several times over, and so does
    // what forgets their text.
    private static let session = WritingSession(later: { seconds, forget in
        Commands.requests.asyncAfter(deadline: .now() + seconds, execute: forget)
    })
    private static var policy = Blocklist.none

    static func handle(_ cmd: String, _ request: [String: Any]) -> [String: Any] {
        guard let blocked = Blocklist.parse(request["blocked"]),
            !blocked.apps.isEmpty, !blocked.hosts.isEmpty
        else { return failure("bad_request") }
        if policy.apps != blocked.apps || policy.hosts != blocked.hosts {
            session.clear()
            policy = blocked
        }
        do {
            switch cmd {
            case "capture-writing":
                Target.clear()
                session.clear()
                guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
                guard let field = FocusedField(blocked: blocked) else { return failure("not_insertable") }
                guard let target = session.capture(field) else {
                    // Typing over it any other way would replace it unseen, with no way back.
                    return failure(field.selects ? "selection_unsupported" : "not_insertable")
                }
                return ["ok": true, "app": field.name, "bundle_id": field.bundle,
                    "target": target, "has_selection": session.hasSelection]
            case "check-writing":
                guard let token = request["target"] as? String, !token.isEmpty else { return failure("bad_request") }
                return session.stillThere(token) ? ["ok": true] : failure("target_changed")
            case "write-text":
                guard let token = request["target"] as? String, !token.isEmpty,
                    let text = request["text"] as? String, !text.isEmpty
                else { return failure("bad_request") }
                if let saved = Target.consume(token) {
                    session.clear()
                    guard let stamp = saved.insertion, let field = FocusedField(blocked: blocked),
                        field.matches(saved),
                        session.compose(token, field: field, digest: Data(stamp.value),
                            range: stamp.range, selection: saved.selection)
                    else { return failure("target_changed") }
                }
                return ["ok": true, "receipt": try session.write(token, text)]
            case "undo-writing":
                guard let receipt = request["receipt"] as? String, !receipt.isEmpty
                else { return failure("bad_request") }
                try session.undo(receipt)
                return ["ok": true, "restored": true]
            default: return failure("unknown_command")
            }
        } catch let error as WritingFailure {
            return failure(error.rawValue)
        } catch {
            return failure("not_confirmed")
        }
    }
}

private struct FocusedField: WritingField {
    let name: String
    let bundle: String
    private let generation = Target.generation
    private let blocked: Blocklist
    private let pid: pid_t
    private let window: AXUIElement
    private let context: Target.WindowContext
    private let field: AXUIElement
    private let url: String?

    // Shells and credential stores can interpret ordinary-looking text as a command or secret.
    private static let excluded = Blocklist(apps: [
        "terminal", "com.apple.terminal", "iterm", "com.googlecode.iterm2", "warp", "dev.warp.warp-stable",
        "ghostty", "com.mitchellh.ghostty", "wezterm", "alacritty", "kitty", "hyper", "tabby",
        "termius", "securecrt", "ssh", "password", "keeper", "proton pass", "roboform",
        "strongbox", "secrets", "com.1password.1password", "com.agilebits.onepassword7",
        "com.bitwarden.desktop", "com.apple.keychainaccess", "com.apple.securityagent",
    ], hosts: [])

    init?(blocked: Blocklist) {
        guard AXIsProcessTrusted(), !System.secureInputEnabled,
            let app = NSWorkspace.shared.frontmostApplication,
            let name = app.localizedName, !name.isEmpty,
            let bundle = app.bundleIdentifier, !bundle.isEmpty, app.bundleURL != nil,
            !blocked.blocksApp(app), !Self.excluded.blocksApp(app)
        else { return nil }
        let browser = Browsers.isSupported(bundle)
        guard browser || !Browsers.isWebBrowser(app) else { return nil }
        let pid = app.processIdentifier
        let front = FrontWindow(pid: pid)
        guard let window = front.pictured,
            let context = Target.WindowContext(window, page: browser, blocked: blocked), context.matches(front),
            let field = Accessibility.element(Accessibility.application(pid), kAXFocusedUIElementAttribute),
            Self.ordinary(field)
        else { return nil }
        let controls = browser ? BrowserControls(scanning: window) : nil
        guard Browsers.captureRefusal(bundleId: bundle, title: front.title,
            saysPrivate: controls?.saysPrivate ?? false, scanCompleted: controls?.completed ?? false) == nil
        else { return nil }
        if let controls {
            guard controls.placed, controls.urls.count == 1, controls.hosts.count == 1,
                controls.urls[0].count < FrontWindow.maxURLCharacters,
                !blocked.blocksHost(controls.hosts[0])
            else { return nil }
        }
        self.url = controls?.urls.first
        self.name = name
        self.bundle = bundle
        self.pid = pid
        self.window = window
        self.context = context
        self.field = field
        self.blocked = blocked
        guard focused(), AppState.settable(field, kAXSelectedTextAttribute),
            AppState.settable(field, kAXSelectedTextRangeAttribute)
        else { return nil }
    }

    private static func ordinary(_ field: AXUIElement) -> Bool {
        let hints = [kAXIdentifierAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute,
            "AXDOMIdentifier"] as [String]
        guard let meta = Accessibility.completeValues(field,
            [kAXRoleAttribute, kAXSubroleAttribute, kAXEnabledAttribute, "AXProtectedContent"] + hints,
            unset: hints),
            let role = meta[kAXRoleAttribute] as? String, role == kAXTextFieldRole || role == kAXTextAreaRole,
            // A text view, as in Notes or TextEdit, says nothing of being enabled.
            meta[kAXEnabledAttribute] as? Bool != false,
            meta["AXProtectedContent"] == nil || meta["AXProtectedContent"] as? Bool == false,
            meta[kAXSubroleAttribute] == nil || meta[kAXSubroleAttribute] as? String == "AXSearchField"
        else { return false }
        let sensitive = ["password", "passcode", "passphrase", "one-time", "verification code",
            "security code", "credit card", "secret", "terminal", "shell prompt", "private key"]
        for key in hints {
            if let hint = meta[key] as? String, sensitive.contains(where: hint.lowercased().contains) {
                return false
            }
        }
        return true
    }

    private func focused() -> Bool {
        let app = Accessibility.application(pid)
        guard generation == Target.generation, !System.secureInputEnabled,
            let front = Accessibility.element(app, kAXFocusedWindowAttribute), CFEqual(front, window),
            let owner = Accessibility.element(field, kAXWindowAttribute), CFEqual(owner, window),
            Target.belongs(field, to: window, page: url),
            Target.WindowContext(window, page: url != nil, blocked: blocked) == context,
            let current = Accessibility.element(app, kAXFocusedUIElementAttribute), CFEqual(current, field),
            NSWorkspace.shared.frontmostApplication?.processIdentifier == pid, !System.secureInputEnabled
        else { return false }
        return true
    }

    func matches(_ snapshot: Target.Snapshot) -> Bool {
        pid == snapshot.pid && CFEqual(window, snapshot.window) && CFEqual(field, snapshot.field)
            && context == snapshot.context && url == snapshot.url && (url != nil) == snapshot.browser
    }

    func digest(_ text: String) -> Data { Data(SHA256.hash(data: Data(text.utf8))) }

    /// Whether something is selected, however much and in however many places.
    var selects: Bool {
        if let ranges = Accessibility.value(field, "AXSelectedTextRanges") as? [Any], ranges.count > 1 {
            return true
        }
        guard let raw = Accessibility.value(field, kAXSelectedTextRangeAttribute),
            CFGetTypeID(raw) == AXValueGetTypeID()
        else { return false }
        var range = CFRange()
        return AXValueGetValue(raw as! AXValue, .cfRange, &range) && range.length > 0
    }

    func read() -> WritingValue? {
        guard let current = now(), current.url == url, current.context == context else { return nil }
        return current.value()
    }

    /// An edit may mark the window's title or change a search page's address. The window and the
    /// field themselves are the same ones.
    func reread() -> (field: WritingField, value: WritingValue)? {
        guard let current = now(), let value = current.value() else { return nil }
        return (current, value)
    }

    private func now() -> FocusedField? {
        guard generation == Target.generation, let current = FocusedField(blocked: blocked),
            current.pid == pid, current.bundle == bundle,
            CFEqual(current.window, window), CFEqual(current.field, field)
        else { return nil }
        return current
    }

    private func value() -> WritingValue? {
        guard Self.ordinary(field), focused(),
            let values = Accessibility.completeValues(field, [kAXValueAttribute,
                kAXSelectedTextRangeAttribute, "AXNumberOfCharacters", "AXSelectedTextRanges"]),
            let text = values[kAXValueAttribute] as? String,
            let raw = values[kAXSelectedTextRangeAttribute] as AnyObject?,
            CFGetTypeID(raw) == AXValueGetTypeID()
        else { return nil }
        if let count = values["AXNumberOfCharacters"] as? NSNumber, count.intValue != text.utf16.count {
            return nil
        }
        if let ranges = values["AXSelectedTextRanges"] as? [Any], ranges.count != 1 { return nil }
        var range = CFRange()
        guard AXValueGetValue(raw as! AXValue, .cfRange, &range), focused() else { return nil }
        return WritingValue(text, NSRange(location: range.location, length: range.length))
    }

    private func rangeValue(_ range: NSRange) -> AXValue? {
        var value = CFRange(location: range.location, length: range.length)
        return AXValueCreate(.cfRange, &value)
    }

    func canReplace(_ value: WritingValue) -> Bool {
        if value.range.length == 0 { return true }
        // A plain string can't bring back mixed styling, links, attachments or unknown runs.
        guard let range = characters(value.range, in: value.text) else { return false }
        // Replacing a paragraph's end joins it to the next, whose first character is read as well.
        let ends = value.text[range].last?.isNewline == true && range.upperBound < value.text.endIndex
        let next = ends ? String(value.text[range.upperBound]).utf16.count : 0
        let asked = NSRange(location: value.range.location, length: value.range.length + next)
        guard let read = WritingValue(value.text, asked), let runs = styled(read) else { return false }
        let last = ends ? runs.last?.style : nil
        var left = value.range.length
        let own = runs.prefix { run in
            defer { left -= run.length }
            return left > 0
        }
        return oneOrdinaryStyle(own.map(\.style), next: last)
    }

    func look(_ value: WritingValue) -> WritingLook? { styled(value).map(WritingLook.init) }

    /// The range's runs, when the app shows them for exactly that text and no attachment is in it.
    private func styled(_ value: WritingValue) -> [(length: Int, style: [String: Any])]? {
        var result: CFTypeRef?
        guard let range = characters(value.range, in: value.text), let selection = rangeValue(value.range),
            focused(), AXUIElementCopyParameterizedAttributeValue(field,
                "AXAttributedStringForRange" as CFString, selection, &result) == .success,
            let attributed = result as? NSAttributedString,
            attributed.string.utf8.elementsEqual(value.text[range].utf8),
            !attributed.string.contains("\u{fffc}")
        else { return nil }
        var runs: [(length: Int, style: [String: Any])] = []
        attributed.enumerateAttributes(in: NSRange(location: 0, length: attributed.length)) { attrs, at, _ in
            runs.append((at.length, Dictionary(uniqueKeysWithValues: attrs.map { ($0.key.rawValue, $0.value) })))
        }
        return runs
    }

    func select(_ range: NSRange) -> Bool {
        guard let value = rangeValue(range), focused() else { return false }
        return AXUIElementSetAttributeValue(field, kAXSelectedTextRangeAttribute as CFString, value) == .success
    }

    /// An app too busy to answer in time, as when it draws its first emoji, still makes the edit:
    /// reading the field again says whether it did.
    func replace(_ text: String) -> Bool {
        guard focused() else { return false }
        let answer = AXUIElementSetAttributeValue(
            field, kAXSelectedTextAttribute as CFString, text as CFTypeRef)
        return answer == .success || answer == .cannotComplete
    }
}
