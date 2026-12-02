// `app-list` and `app-resolve`: the user's apps an app-* command can drive, and launching one in the background.
import AppKit

enum Apps {
    private static let launchTimeout: DispatchTimeInterval = .seconds(4)
    private static let folders = [
        "/Applications", "/Applications/Utilities", "/System/Applications",
        "/System/Applications/Utilities", NSHomeDirectory() + "/Applications",
    ]

    /// Apps with a Dock presence only: Spotlight, Notification Center and menu extras aren't listed.
    static func list() -> [String: Any] {
        let apps = NSWorkspace.shared.runningApplications
            .filter { $0.activationPolicy == .regular && !$0.isTerminated }
            .map(AppTarget.describe)
        return ["ok": true, "apps": apps]
    }

    /// The running app with this bundle id or name (either ignoring case), or with `launch` the
    /// installed one opened without activating it. A Chromium browser comes to the front anyway.
    static func resolve(name: String?, bundleId: String?, launch: Bool) -> [String: Any] {
        let running = NSWorkspace.shared.runningApplications.first {
            $0.activationPolicy == .regular && !$0.isTerminated && matches($0, name, bundleId)
        }
        if let running { return ["ok": true, "app": AppTarget.describe(running), "launched": false] }
        guard let url = installed(name: name, bundleId: bundleId) else {
            return failure("app_not_found")
        }
        guard launch else { return failure("app_not_running") }
        guard let app = open(url) else { return failure("launch_failed") }
        return ["ok": true, "app": AppTarget.describe(app), "launched": true]
    }

    private static func matches(_ app: NSRunningApplication, _ name: String?, _ bundleId: String?)
        -> Bool
    {
        if let bundleId { return app.bundleIdentifier?.caseInsensitiveCompare(bundleId) == .orderedSame }
        guard let name else { return false }
        return app.localizedName?.caseInsensitiveCompare(name) == .orderedSame
    }

    private static func installed(name: String?, bundleId: String?) -> URL? {
        if let bundleId { return NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleId) }
        guard let name, !name.contains("/") else { return nil }
        return folders.lazy
            .map { URL(fileURLWithPath: $0).appendingPathComponent(name + ".app") }
            .first { FileManager.default.fileExists(atPath: $0.path) }
    }

    /// Waits on a semaphore, not the run loop: spinning it would answer the next request first.
    private static func open(_ url: URL) -> NSRunningApplication? {
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = false
        configuration.addsToRecentItems = false
        let opened = DispatchSemaphore(value: 0)
        var launched: NSRunningApplication?
        NSWorkspace.shared.openApplication(at: url, configuration: configuration) { app, _ in
            launched = app
            opened.signal()
        }
        guard opened.wait(timeout: .now() + launchTimeout) == .success else { return nil }
        return launched
    }
}
