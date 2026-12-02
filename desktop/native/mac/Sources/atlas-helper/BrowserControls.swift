// The browser's controls establish privacy; page contents never do.
import AppKit
import ApplicationServices

struct BrowserControls {
    /// Requests are serialized by the helper; both consumers share the first-exposure wait.
    private static var exposed: Set<pid_t> = []
    private(set) var urls: [String] = []
    private(set) var hosts: [String] = []
    private(set) var saysPrivate = false
    private(set) var completed = false
    private(set) var placed = false
    private static let attributes = [
        kAXRoleAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute, kAXChildrenAttribute,
    ] as [String]

    /// Electron and Chromium construct their accessibility trees only after these requests.
    static func expose(_ app: NSRunningApplication) {
        let element = Accessibility.application(app.processIdentifier)
        AXUIElementSetAttributeValue(element, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        let chromium = Browsers.isChromium(app.bundleIdentifier)
        if chromium {
            AXUIElementSetAttributeValue(element, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
        }
        exposed = exposed.filter { NSRunningApplication(processIdentifier: $0) != nil }
        if exposed.insert(app.processIdentifier).inserted, chromium {
            Thread.sleep(forTimeInterval: 0.3)
        }
    }

    /// Bounded breadth-first scan outside web areas. Completing the controls scan doesn't
    /// require a page URL (a browser's new-tab page may have none); Glances also needs placement.
    init(scanning window: AXUIElement?) {
        guard let window else { return }
        let deadline = Date().addingTimeInterval(0.3)
        var queue = [window]
        var next = 0
        var addressed = true
        while next < queue.count {
            guard next < 2000, Date() < deadline else { return }
            let element = queue[next]
            next += 1
            guard let role = Accessibility.string(element, kAXRoleAttribute) else { return }
            if role == "AXWebArea" {
                if let url = Accessibility.value(element, "AXURL") as? URL,
                    let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https"
                {
                    urls.append(String(url.absoluteString.prefix(FrontWindow.maxURLCharacters)))
                    if let host = url.host { hosts.append(host) }
                } else {
                    addressed = false
                }
                continue
            }
            guard let values = Accessibility.completeValues(element, Self.attributes),
                values[kAXRoleAttribute] != nil
            else { return }
            if !saysPrivate {
                saysPrivate = [kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute]
                    .compactMap { values[$0] as? String }.contains(where: Browsers.labelsPrivate)
            }
            queue += (values[kAXChildrenAttribute] as? [AXUIElement]) ?? []
        }
        guard Date() < deadline else { return }
        completed = true
        placed = addressed
    }
}
