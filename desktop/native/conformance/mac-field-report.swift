// What macOS says of the field in focus in the app with this pid, for a check that failed: its
// attributes, what can be set, and the style of its text. Used on the fixture alone.
import AppKit
import ApplicationServices

func value(_ element: AXUIElement, _ name: String) -> AnyObject? {
    var found: CFTypeRef?
    return AXUIElementCopyAttributeValue(element, name as CFString, &found) == .success ? found : nil
}

let app = AXUIElementCreateApplication(pid_t(CommandLine.arguments[1])!)
guard let focused = value(app, kAXFocusedUIElementAttribute) else {
    print("no field is in focus")
    exit(0)
}
let field = focused as! AXUIElement
var names: CFArray?
AXUIElementCopyAttributeNames(field, &names)
print("attributes:", (names as? [String] ?? []).sorted().joined(separator: " "))
for name in [kAXRoleAttribute, kAXSubroleAttribute, kAXEnabledAttribute, "AXProtectedContent", "AXNumberOfCharacters"] {
    var found: CFTypeRef?
    let error = AXUIElementCopyAttributeValue(field, name as CFString, &found)
    print("\(name): \(found.map { "\($0)" } ?? "none") (\(error.rawValue))")
}
for name in [kAXValueAttribute, kAXSelectedTextAttribute, kAXSelectedTextRangeAttribute] {
    var settable = DarwinBoolean(false)
    AXUIElementIsAttributeSettable(field, name as CFString, &settable)
    print("\(name) can be set: \(settable.boolValue)")
}
// Read together, as the helper does: one failed read there stops the whole.
let together = [
    kAXIdentifierAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute, "AXDOMIdentifier",
    kAXValueAttribute, kAXSelectedTextRangeAttribute, "AXNumberOfCharacters", "AXSelectedTextRanges",
]
var values: CFArray?
let read = AXUIElementCopyMultipleAttributeValues(field, together as CFArray, [], &values)
print("read together: \(read.rawValue)")
for (name, value) in zip(together, values as? [Any] ?? []) {
    print("  \(name): \(String(describing: value).prefix(200))")
}
var element = field
while let parent = value(element, kAXParentAttribute) {
    element = parent as! AXUIElement
    print("inside: \(value(element, kAXRoleAttribute) ?? "none" as AnyObject)")
}
if let owner = value(field, kAXWindowAttribute), let front = value(app, kAXFocusedWindowAttribute) {
    print("in the front window: \(CFEqual(owner, front))")
}
print("selected ranges: \((value(field, "AXSelectedTextRanges") as? [Any])?.count ?? -1)")
var range = CFRange(location: 0, length: min(20, (value(field, "AXNumberOfCharacters") as? Int) ?? 0))
var styled: CFTypeRef?
let asked = AXUIElementCopyParameterizedAttributeValue(
    field, "AXAttributedStringForRange" as CFString, AXValueCreate(.cfRange, &range)!, &styled)
print("styled text: \(asked.rawValue)")
if let styled = styled as? NSAttributedString {
    styled.enumerateAttributes(in: NSRange(location: 0, length: styled.length)) { attributes, at, _ in
        print("  \(at): \(attributes.map { "\($0.key.rawValue)=\($0.value)" }.sorted())")
    }
}
