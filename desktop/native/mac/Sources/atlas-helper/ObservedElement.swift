// The AX handle may stay alive while its row moves, is reused, or changes its value.
import ApplicationServices
import CryptoKit
import Foundation

struct ObservedElement {
    let element: AXUIElement
    private let observed: Identity

    private static let attributes = [
        kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute,
        kAXPlaceholderValueAttribute, kAXEnabledAttribute, kAXPositionAttribute, kAXSizeAttribute,
        kAXValueAttribute, kAXSelectedAttribute,
    ] as [String]

    private struct Identity: Equatable {
        let role: String?
        let subrole: String?
        let frame: CGRect?
        let enabled: Bool?
        let selected: Bool?
        let labels: [String?]
        let value: SHA256.Digest?

        init(_ values: [String: Any]) {
            role = values[kAXRoleAttribute] as? String
            subrole = values[kAXSubroleAttribute] as? String
            frame = Accessibility.frame(of: values)
            enabled = values[kAXEnabledAttribute] as? Bool
            selected = values[kAXSelectedAttribute] as? Bool
            labels = [kAXTitleAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute]
                .map { values[$0] as? String }
            // Compare the value before a press without retaining field contents.
            let raw = values[kAXValueAttribute]
            if subrole != "AXSecureTextField",
                let text = (raw as? String) ?? (raw as? NSNumber)?.stringValue
            {
                value = SHA256.hash(data: Data(text.utf8))
            } else {
                value = nil
            }
        }
    }

    init(_ element: AXUIElement, values: [String: Any]) {
        self.element = element
        observed = Identity(values)
    }

    func validatePress(in window: AppWindow, strict: Bool) throws {
        // Menu items need not have an AXWindow. Explicitly window-scoped input always does.
        if let owner = Accessibility.element(element, kAXWindowAttribute) {
            guard CFEqual(owner, window.element) else { throw Refusal("snapshot_expired") }
        } else if strict {
            throw Refusal("element_not_found")
        }
        guard let values = Accessibility.completeValues(element, Self.attributes) else {
            throw Refusal("element_not_found")
        }
        let current = Identity(values)
        guard current.role != nil, current == observed else { throw Refusal("snapshot_expired") }
        if strict {
            guard current.enabled == true else { throw Refusal("element_not_found") }
            guard let frame = current.frame, frame.width > 0, frame.height > 0,
                frame.intersects(window.frame)
            else { throw Refusal("element_offscreen") }
        }
    }
}
