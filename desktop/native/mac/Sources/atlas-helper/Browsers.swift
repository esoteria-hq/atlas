// Web browsers: any app Launch Services lists for an https address (what `window-text` treats as
// one), and the supported browsers by bundle id, whose tab URL `capture` reads and whose private
// windows are known.
import AppKit
import ApplicationServices

enum Browsers {
    /// Each app's answer to `isWebBrowser`, by its bundle's path: an app's claims change only when
    /// it is reinstalled, and a browser installed later is a new path, asked afresh.
    private static var webBrowsers: [String: Bool] = [:]

    /// Whether the app is a web browser: Launch Services lists it among the apps that open an
    /// https address. A general rule, so Firefox, Zen, Orion or one no list names is a browser
    /// too; an Electron app (Slack, Notion, VS Code) claims only its own scheme and isn't. A few
    /// other apps claim https too (iTerm, ChatGPT), and are treated as browsers: leaning to refusing.
    /// Asked on `window-text`'s one queue only.
    static func isWebBrowser(_ app: NSRunningApplication) -> Bool {
        guard let bundle = app.bundleURL?.resolvingSymlinksInPath().path else { return false }
        if let known = webBrowsers[bundle] { return known }
        let https = URL(string: "https://example.com")!  // a constant, always a URL
        let handlers = NSWorkspace.shared.urlsForApplications(toOpen: https)
        let browser = handlers.contains { $0.resolvingSymlinksInPath().path == bundle }
            || app.bundleIdentifier.map { id in
                handlers.contains { Bundle(url: $0)?.bundleIdentifier == id }
            } ?? false
        webBrowsers[bundle] = browser
        return browser
    }

    /// Chromium-based: their page text appears in Accessibility only once `AXEnhancedUserInterface`
    /// is set on the app (Dia, Arc and Comet are Chromium too).
    private static let chromium: Set<String> = [
        "com.google.Chrome", "com.google.Chrome.canary", "org.chromium.Chromium",
        "com.brave.Browser", "com.microsoft.edgemac", "company.thebrowser.Browser",
        "company.thebrowser.dia", "ai.perplexity.comet", "com.vivaldi.Vivaldi",
        "com.operasoftware.Opera",
    ]
    private static let safari: Set<String> = ["com.apple.Safari", "com.apple.SafariTechnologyPreview"]

    /// A supported browser: one whose tab URL `capture` reads, and whose private windows
    /// `window-text` knows how to tell (`labelsPrivate`, `titlesPrivate`).
    static func isSupported(_ bundleId: String?) -> Bool {
        guard let bundleId else { return false }
        return chromium.contains(bundleId) || safari.contains(bundleId)
    }

    static func isChromium(_ bundleId: String?) -> Bool {
        bundleId.map(chromium.contains) ?? false
    }

    /// Keep this list current as unsupported browsers appear. HTTPS handlers are not enough:
    /// iTerm and ChatGPT register for HTTPS too, but Compose must still see their ordinary windows.
    private static let uncheckableBrowsers: Set<String> = [
        "org.mozilla.firefox", "org.mozilla.firefoxdeveloperedition", "org.mozilla.nightly",
        "com.kagi.kagimacos", "com.kagi.kagimacos.rc",
        // Zen 1.24.2b: macOS Info.plist and codesign identifier verified on 2026-11-14.
        "app.zen-browser.zen",
    ]

    /// The privacy decision uses only identity, window title and the browser's own controls.
    static func captureRefusal(
        bundleId: String?, title: String?, saysPrivate: Bool, scanCompleted: Bool
    ) -> String? {
        if titlesPrivate(title) || saysPrivate { return "private_window" }
        if let bundleId, uncheckableBrowsers.contains(bundleId.lowercased()) {
            return "unchecked_browser"
        }
        if isSupported(bundleId), !scanCompleted { return "private_window" }
        return nil
    }

    /// What a browser's own controls (never the page) are called in a private window: Chrome,
    /// Arc, Dia and Comet label the profile button "Incognito", Edge "InPrivate", Brave, Opera and
    /// Vivaldi "Private". Best effort: a bookmark named "Private" refuses a normal window too.
    private static let privateLabels: Set<String> = [
        "incognito", "inprivate", "private", "private browsing", "private window",
    ]
    /// Window title endings some browsers add in a private window.
    private static let privateTitleEndings = [
        " - incognito", " — incognito", " (incognito)", " - inprivate", " — inprivate",
        " (inprivate)", " - private browsing", " — private browsing", " - private", " — private",
        " (private)",
    ]

    static func labelsPrivate(_ text: String) -> Bool {
        privateLabels.contains(text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())
    }

    static func titlesPrivate(_ title: String?) -> Bool {
        guard let title = title?.lowercased() else { return false }
        return privateTitleEndings.contains { title.hasSuffix($0) }
    }
}
