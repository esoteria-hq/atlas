// `window-text`: the front window's visible text through Accessibility (never a picture), with its app, title and a browser tab's URL.
import AppKit
import ApplicationServices

enum WindowText {
    static let maxCharacters = 30_000
    private static let maxVisited = 6000
    private static let maxDepth = 80
    /// Short, since the helper answers one request at a time: a Compose press waits behind a read.
    private static let walkTime: TimeInterval = 0.5
    private static let attributes = [
        kAXRoleAttribute, kAXSubroleAttribute, kAXValueAttribute, kAXTitleAttribute,
        kAXDescriptionAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXChildrenAttribute,
    ] as [String]
    /// Roles whose title is text on the screen; any other's is a control's name.
    private static let titledRoles: Set<String> = ["AXStaticText", "AXHeading", "AXLink"]

    /// The app (`pid`, else the front app) and its window's text, or the first refusal in the
    /// contract's order: secure input, a blocked app, Accessibility, no window, a blocked host, a
    /// page it can't place, a private window. A refusal carries nothing read from the window.
    static func read(pid: pid_t?, blocked: Blocklist) -> [String: Any] {
        let app: NSRunningApplication
        if let pid {
            guard let running = NSRunningApplication(processIdentifier: pid), !running.isTerminated
            else { return failure("app_not_running") }
            app = running
        } else {
            guard let front = NSWorkspace.shared.frontmostApplication else {
                return failure("no_frontmost_app")
            }
            app = front
        }
        if System.secureInputEnabled { return failure("secure_input") }
        if blocked.blocksApp(app) { return failure("blocked_app") }
        guard AXIsProcessTrusted() else { return failure("accessibility_denied") }
        let isBrowser = Browsers.isWebBrowser(app)
        BrowserControls.expose(app)
        let window = FrontWindow(pid: app.processIdentifier)
        guard let element = window.pictured, let frame = window.frame else {
            return failure("no_window")
        }
        var url: String?
        if isBrowser {
            // A browser's window is read only once its page is placed: every page's address
            // read and none blocked, and its own controls all seen in a browser whose private
            // windows are known, none saying private.
            let chrome = BrowserControls(scanning: element)
            if chrome.hosts.contains(where: blocked.blocksHost) {
                return failure("blocked_host")
            }
            guard let first = chrome.urls.first, chrome.placed,
                Browsers.isSupported(app.bundleIdentifier)
            else { return failure("unknown_page") }
            if chrome.saysPrivate || Browsers.titlesPrivate(window.title) {
                return failure("private_window")
            }
            url = first
        }
        var walk = Walk(window: frame, deadline: Date().addingTimeInterval(walkTime))
        walk.visit(element, depth: 0)
        // A password field may have taken the keyboard while the window was read.
        if System.secureInputEnabled { return failure("secure_input") }
        var reply = System.describe(app)
        if let title = window.title { reply["title"] = title }
        if let url { reply["url"] = url }
        reply["text"] = walk.lines.joined(separator: "\n")
        reply["truncated"] = walk.truncated
        return reply
    }

    /// The window's tree in reading order, an element's text before its children's. An element
    /// wholly outside the window (scrolled away) is skipped with its children.
    private struct Walk {
        let window: CGRect
        let deadline: Date
        var lines: [String] = []
        var characters = 0
        var visited = 0
        var truncated = false

        mutating func visit(_ element: AXUIElement, depth: Int) {
            guard characters < maxCharacters, visited < maxVisited, Date() < deadline else {
                truncated = true
                return
            }
            visited += 1
            let values = Accessibility.values(element, attributes)
            if let frame = Accessibility.frame(of: values), frame.width > 0, frame.height > 0,
                !frame.intersects(window)
            {
                return
            }
            let role = values[kAXRoleAttribute] as? String ?? ""
            // A password field's value is never read.
            if values[kAXSubroleAttribute] as? String != "AXSecureTextField" {
                if let value = values[kAXValueAttribute] as? String { add(value) }
                if titledRoles.contains(role), let title = values[kAXTitleAttribute] as? String {
                    add(title)
                }
            }
            guard depth < maxDepth else {
                truncated = true
                return
            }
            for child in (values[kAXChildrenAttribute] as? [AXUIElement]) ?? [] {
                visit(child, depth: depth + 1)
            }
        }

        /// One line of text; a repeat of the line before it (a link and its label) is dropped.
        private mutating func add(_ text: String) {
            let line = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !line.isEmpty, line != lines.last else { return }
            let room = maxCharacters - characters - (lines.isEmpty ? 0 : 1)
            guard room > 0 else {
                truncated = true
                return
            }
            let kept = line.count > room ? String(line.prefix(room)) : line
            if kept.count < line.count { truncated = true }
            lines.append(kept)
            characters += kept.count + (lines.count > 1 ? 1 : 0)
        }
    }
}
