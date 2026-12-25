// Typed reads over the Accessibility API; nil or empty when the app doesn't answer or isn't trusted.
import ApplicationServices

enum Accessibility {
    /// The app's element. Sets the process-wide messaging timeout to 1 s, as insert-text does: a
    /// hung app would otherwise hold every read for the 6 s default.
    static func application(_ pid: pid_t) -> AXUIElement {
        AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 1.0)
        return AXUIElementCreateApplication(pid)
    }

    static func value(_ element: AXUIElement, _ attribute: String) -> CFTypeRef? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attribute as CFString, &value) == .success
        else { return nil }
        return value
    }

    static func string(_ element: AXUIElement, _ attribute: String) -> String? {
        value(element, attribute) as? String
    }

    static func flag(_ element: AXUIElement, _ attribute: String) -> Bool {
        (value(element, attribute) as? Bool) ?? false
    }

    static func element(_ element: AXUIElement, _ attribute: String) -> AXUIElement? {
        guard let value = value(element, attribute), CFGetTypeID(value) == AXUIElementGetTypeID()
        else { return nil }
        return (value as! AXUIElement)  // the type id was checked above
    }

    static func elements(_ element: AXUIElement, _ attribute: String) -> [AXUIElement] {
        (value(element, attribute) as? [AXUIElement]) ?? []
    }

    /// Position and size in global points, top-left origin: the window list's space too.
    static func frame(_ element: AXUIElement) -> CGRect? {
        var origin = CGPoint.zero
        var size = CGSize.zero
        guard
            let position = value(element, kAXPositionAttribute),
            CFGetTypeID(position) == AXValueGetTypeID(),
            AXValueGetValue(position as! AXValue, .cgPoint, &origin),
            let extent = value(element, kAXSizeAttribute),
            CFGetTypeID(extent) == AXValueGetTypeID(),
            AXValueGetValue(extent as! AXValue, .cgSize, &size),
            size.width > 0, size.height > 0
        else { return nil }
        return CGRect(origin: origin, size: size)
    }

    /// Several attributes in one round trip, by name; an attribute the element lacks is absent.
    static func values(_ element: AXUIElement, _ attributes: [String]) -> [String: Any] {
        readValues(element, attributes, allowPartial: true) ?? [:]
    }

    /// A privacy scan must distinguish an absent attribute from a read that didn't finish.
    /// AppKit says a text it was never given, such as a text view's description, failed rather than
    /// has no value. For those named in `unset`, that answer means absent too; a read the app never
    /// answered still doesn't.
    static func completeValues(
        _ element: AXUIElement, _ attributes: [String], unset: [String] = []
    ) -> [String: Any]? {
        readValues(element, attributes, allowPartial: false, unset: unset)
    }

    private static func readValues(
        _ element: AXUIElement, _ attributes: [String], allowPartial: Bool, unset: [String] = []
    ) -> [String: Any]? {
        var result: CFArray?
        guard
            AXUIElementCopyMultipleAttributeValues(element, attributes as CFArray, [], &result)
                == .success,
            let values = result as? [Any]
        else { return nil }
        guard values.count == attributes.count else { return nil }
        var named: [String: Any] = [:]
        for (name, value) in zip(attributes, values) {
            // A missing attribute comes back as an AXValue wrapping the error.
            if let wrapped = value as AnyObject?, CFGetTypeID(wrapped) == AXValueGetTypeID(),
                AXValueGetType(wrapped as! AXValue) == .axError
            {
                var error = AXError.failure
                AXValueGetValue(wrapped as! AXValue, .axError, &error)
                let absent = error == .attributeUnsupported || error == .noValue
                    || (error == .failure && unset.contains(name))
                if !allowPartial, !absent { return nil }
                continue
            }
            named[name] = value
        }
        return named
    }

    /// Position and size from a `values` read that asked for both, global points; may be empty.
    static func frame(of values: [String: Any]) -> CGRect? {
        var origin = CGPoint.zero
        var size = CGSize.zero
        guard
            let position = values[kAXPositionAttribute] as AnyObject?,
            CFGetTypeID(position) == AXValueGetTypeID(),
            AXValueGetValue(position as! AXValue, .cgPoint, &origin),
            let extent = values[kAXSizeAttribute] as AnyObject?,
            CFGetTypeID(extent) == AXValueGetTypeID(),
            AXValueGetValue(extent as! AXValue, .cgSize, &size)
        else { return nil }
        return CGRect(origin: origin, size: size)
    }
}
