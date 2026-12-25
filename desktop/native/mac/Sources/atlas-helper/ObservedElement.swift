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

    private static let labels = [
        kAXTitleAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute,
    ] as [String]

    private struct Identity: Equatable {
        let role: String?
        let subrole: String?
        let frame: CGRect?
        let enabled: Bool?
        let selected: Bool?
        let labels: [String?]
        let value: SHA256.Digest?

        /// The same control, whatever it shows now: a player's button may read its running time.
        func isStill(_ other: Identity) -> Bool {
            role == other.role && subrole == other.subrole && frame == other.frame
                && labels == other.labels
        }

        init(_ values: [String: Any]) {
            role = values[kAXRoleAttribute] as? String
            subrole = values[kAXSubroleAttribute] as? String
            frame = Accessibility.frame(of: values)
            enabled = values[kAXEnabledAttribute] as? Bool
            selected = values[kAXSelectedAttribute] as? Bool
            labels = ObservedElement.labels.map { values[$0] as? String }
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
        let unset = strict ? Self.labels : Self.attributes.filter { $0 != kAXRoleAttribute }
        guard let values = Accessibility.completeValues(element, Self.attributes, unset: unset) else {
            throw Refusal("element_not_found")
        }
        let current = Identity(values)
        guard current.role != nil, strict ? current == observed : current.isStill(observed)
        else { throw Refusal("snapshot_expired") }
        if strict {
            guard current.enabled == true else { throw Refusal("element_not_found") }
            guard let frame = current.frame, frame.width > 0, frame.height > 0,
                frame.intersects(window.frame)
            else { throw Refusal("element_offscreen") }
        }
    }
}
