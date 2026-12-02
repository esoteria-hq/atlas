// Production Accessibility parsing and browser scan against explicit AX success/error ports.
import AppKit
import ApplicationServices

struct FrontWindow { static let maxURLCharacters = 2000 }
enum Fixture {
    static var childrenError = AXError.cannotComplete
    static var titleError: AXError?
    static var roleError: AXError?
}

func AXUIElementCopyAttributeValue(
    _ element: AXUIElement, _ attribute: CFString, _ value: UnsafeMutablePointer<CFTypeRef?>
) -> AXError {
    if let error = Fixture.roleError { return error }
    value.pointee = "AXWindow" as CFString
    return .success
}

func AXUIElementCopyMultipleAttributeValues(
    _ element: AXUIElement, _ attributes: CFArray, _ options: AXCopyMultipleAttributeOptions,
    _ result: UnsafeMutablePointer<CFArray?>
) -> AXError {
    func wrapped(_ error: AXError) -> AXValue {
        var error = error
        return AXValueCreate(.axError, &error)!
    }
    let values: [Any] = (attributes as! [String]).map { attribute in
        switch attribute {
        case kAXRoleAttribute: return "AXWindow"
        case kAXTitleAttribute: return Fixture.titleError.map(wrapped) ?? "Public" as Any
        case kAXChildrenAttribute: return wrapped(Fixture.childrenError)
        default: return wrapped(.attributeUnsupported)
        }
    }
    result.pointee = values as CFArray
    return .success
}

@main
enum BrowserControlsTests {
    static func main() {
        let window = AXUIElementCreateApplication(42990)
        precondition(!BrowserControls(scanning: window).completed,
            "A failed children read must not count as a leaf and complete the privacy scan")
        for absent in [AXError.attributeUnsupported, AXError.noValue] {
            Fixture.childrenError = absent
            precondition(BrowserControls(scanning: window).completed,
                "A successful leaf with no children must complete the scan")
        }
        Fixture.titleError = .cannotComplete
        precondition(!BrowserControls(scanning: window).completed,
            "A failed label read leaves privacy unknown")
        Fixture.titleError = nil
        Fixture.roleError = .cannotComplete
        precondition(!BrowserControls(scanning: window).completed)
        precondition(!BrowserControls(scanning: nil).completed)
        print("PASS browser controls: AX failures refuse, unsupported/no-value leaf attributes complete")
    }
}
