// Linux stand-ins for the macOS types the helper's sources under test name, so their logic runs
// without a Mac (mac_screen_input.py). A Mac uses the real ones. Never part of the helper.
@_exported import Foundation
public typealias CFTypeRef = Any
public typealias CFString = String
public typealias CFURL = URL
public typealias CFData = NSMutableData
public typealias CFMutableData = NSMutableData
public typealias CFDictionary = Any
public typealias CFArray = [Any]
public typealias CFTypeID = UInt
public typealias CFBoolean = Bool
public let kCFBooleanTrue: Bool! = true
public final class AXUIElement: Hashable {
  public let id: Int32
  public init(_ id: Int32) { self.id = id }
  public static func == (a: AXUIElement, b: AXUIElement) -> Bool { a.id == b.id }
  public func hash(into h: inout Hasher) { h.combine(id) }
}
public final class AXValue {}
public enum AXValueType { case cgPoint, cgSize, cfRange, axError }
public struct CFRange { public var location = 0; public var length = 0; public init() {}; public init(location: Int, length: Int) { self.location = location; self.length = length } }
public enum AXError { case success, failure, cannotComplete, actionUnsupported, notImplemented, invalidUIElement }
public func AXValueGetTypeID() -> CFTypeID { 3 }
public func AXUIElementGetTypeID() -> CFTypeID { 4 }
public func AXValueGetValue<T>(_ v: AXValue, _ t: AXValueType, _ out: inout T) -> Bool { false }
public func CFBooleanGetTypeID() -> CFTypeID { 1 }
public func CFGetTypeID(_ v: Any) -> CFTypeID {
  if v is AXUIElement { return 4 }; if v is AXValue { return 3 }
  if let n = v as? NSNumber, String(cString: n.objCType) == "c" || String(cString: n.objCType) == "B" { return 1 }
  return 2
}
public func CFEqual(_ a: AXUIElement, _ b: AXUIElement) -> Bool { a == b }
public func AXUIElementCreateApplication(_ p: pid_t) -> AXUIElement { AXUIElement(p) }
public func AXUIElementCreateSystemWide() -> AXUIElement { AXUIElement(-1) }
public func AXUIElementCopyElementAtPosition(_ e: AXUIElement, _ x: Float, _ y: Float, _ out: inout AXUIElement?) -> AXError { .failure }
public func AXUIElementGetPid(_ e: AXUIElement, _ p: inout pid_t) -> AXError { .failure }
public func AXIsProcessTrusted() -> Bool { true }
public func IsSecureEventInputEnabled() -> Bool { false }
public let kAXRoleAttribute = "AXRole", kAXSubroleAttribute = "AXSubrole", kAXTitleAttribute = "AXTitle", kAXDescriptionAttribute = "AXDescription"
public let kAXValueAttribute = "AXValue", kAXChildrenAttribute = "AXChildren", kAXSelectedTextAttribute = "AXSelectedText", kAXSelectedTextRangeAttribute = "AXSelectedTextRange"
public let kAXFocusedUIElementAttribute = "AXFocusedUIElement", kAXFocusedWindowAttribute = "AXFocusedWindow", kAXWindowAttribute = "AXWindow", kAXParentAttribute = "AXParent", kAXWindowRole = "AXWindow"
public let kVK_ANSI_C = 8
public typealias CGKeyCode = UInt16
public typealias CGWindowID = UInt32
public let kCGNullWindowID: CGWindowID = 0
public let kCGWindowNumber = "kCGWindowNumber", kCGWindowOwnerPID = "kCGWindowOwnerPID", kCGWindowBounds = "kCGWindowBounds", kCGWindowLayer = "kCGWindowLayer"
public let kCGWindowAlpha = "kCGWindowAlpha", kCGWindowIsOnscreen = "kCGWindowIsOnscreen", kCGWindowName = "kCGWindowName"
public struct CGWindowListOption: OptionSet { public let rawValue: Int; public init(rawValue: Int) { self.rawValue = rawValue }
  public static let optionOnScreenOnly = Self(rawValue: 1), excludeDesktopElements = Self(rawValue: 2), optionAll = Self(rawValue: 4) }
public enum CGWindowLevelKey { case cursorWindow }
public func CGWindowLevelForKey(_ k: CGWindowLevelKey) -> Int32 { 2147483630 }
public struct CGEventFlags: OptionSet { public let rawValue: UInt64; public init(rawValue: UInt64) { self.rawValue = rawValue }
  public static let maskAlternate = Self(rawValue: 1), maskCommand = Self(rawValue: 2), maskControl = Self(rawValue: 4), maskShift = Self(rawValue: 8) }
public enum CGEventSourceStateID { case privateState, combinedSessionState }
extension CGRect {
  public init?(dictionaryRepresentation d: Any) {
    guard let d = d as? NSDictionary, let x = d["X"] as? Double, let y = d["Y"] as? Double, let w = d["Width"] as? Double, let h = d["Height"] as? Double else { return nil }
    self.init(x: x, y: y, width: w, height: h) }
}
// Images
public final class CGImageSource {}; public final class CGImage {}; public final class CGColorSpace { public static let sRGB = "s"; public init?(name: String) {} }
public struct CGColor { public init(red: Double, green: Double, blue: Double, alpha: Double) {}; public init(gray: Double, alpha: Double) {} }
public enum CGImageAlphaInfo: UInt32 { case noneSkipLast }
public enum CGInterpolationQuality { case high }
public final class CGContext { public var interpolationQuality = CGInterpolationQuality.high
  public init?(data: UnsafeMutableRawPointer?, width: Int, height: Int, bitsPerComponent: Int, bytesPerRow: Int, space: CGColorSpace, bitmapInfo: UInt32) {}
  public func draw(_ i: CGImage, in r: CGRect) {}; public func setFillColor(_ c: CGColor) {}; public func fill(_ r: CGRect) {}; public func makeImage() -> CGImage? { CGImage() } }
public func CGImageSourceCreateWithURL(_ u: URL, _ o: Any?) -> CGImageSource? { CGImageSource() }
public func CGImageSourceCreateImageAtIndex(_ s: CGImageSource, _ i: Int, _ o: Any?) -> CGImage? { CGImage() }
public func CGImageSourceCopyPropertiesAtIndex(_ s: CGImageSource, _ i: Int, _ o: Any?) -> Any? { nil }
public func CGImageSourceCreateThumbnailAtIndex(_ s: CGImageSource, _ i: Int, _ o: Any?) -> CGImage? { nil }
public let kCGImagePropertyPixelWidth = "w", kCGImagePropertyPixelHeight = "h", kCGImageSourceCreateThumbnailFromImageAlways = "a", kCGImageSourceCreateThumbnailWithTransform = "t", kCGImageSourceThumbnailMaxPixelSize = "m", kCGImageDestinationLossyCompressionQuality = "q"
public final class CGImageDestination { let d: NSMutableData; init(_ d: NSMutableData) { self.d = d } }
public func CGImageDestinationCreateWithData(_ d: NSMutableData, _ t: String, _ n: Int, _ o: Any?) -> CGImageDestination? { CGImageDestination(d) }
public func CGImageDestinationAddImage(_ d: CGImageDestination, _ i: CGImage, _ p: Any?) {}
public func CGImageDestinationFinalize(_ d: CGImageDestination) -> Bool { d.d.append(Data([1])); return true }
public struct UTType { public static let jpeg = UTType(); public let identifier = "public.jpeg" }
public func autoreleasepool<T>(_ f: () throws -> T) rethrows -> T { try f() }
public let kAXWindowsAttribute = "AXWindows"
public let kAXPressAction = "AXPress", kAXShowMenuAction = "AXShowMenu", kAXFocusedAttribute = "AXFocused", kAXEnabledAttribute = "AXEnabled"
public let kAXTextFieldRole = "AXTextField", kAXTextAreaRole = "AXTextArea", kAXComboBoxRole = "AXComboBox", kAXScrollAreaRole = "AXScrollArea"
public let kAXPositionAttribute = "AXPosition", kAXSizeAttribute = "AXSize", kAXSelectedAttribute = "AXSelected", kAXPlaceholderValueAttribute = "AXPlaceholderValue"
public let kAXVerticalScrollBarAttribute = "AXVerticalScrollBar"
