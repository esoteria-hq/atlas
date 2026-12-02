// Whether macOS lets Atlas record the Mac's own sound (a meeting's other side), and its prompt.
import Foundation

/// macOS has no public way to read or ask for audio capture (kTCCServiceAudioCapture): a process
/// tap returns silence when refused and prompts only once capture starts. So, as other Mac
/// recorders do, this reads and asks through TCC's own functions, loaded at run time; where they
/// are missing (a future macOS), the state is "unknown" and asking does nothing.
enum MeetingAudioAccess {
    private typealias Preflight = @convention(c) (CFString, CFDictionary?) -> Int
    private typealias Request = @convention(c) (CFString, CFDictionary?, @escaping (Bool) -> Void) -> Void
    private static let service = "kTCCServiceAudioCapture" as CFString

    private static let tcc: UnsafeMutableRawPointer? =
        dlopen("/System/Library/PrivateFrameworks/TCC.framework/Versions/A/TCC", RTLD_NOW)

    private static func symbol<T>(_ name: String, as type: T.Type) -> T? {
        guard let tcc, let found = dlsym(tcc, name) else { return nil }
        return unsafeBitCast(found, to: type)
    }

    /// Process taps, and with them meeting recording, need macOS 14.2.
    private static var supported: Bool {
        ProcessInfo.processInfo.isOperatingSystemAtLeast(
            OperatingSystemVersion(majorVersion: 14, minorVersion: 2, patchVersion: 0))
    }

    /// "granted", "denied", "not_asked", or "unknown" (an older macOS, or the functions are gone).
    static func status() -> String {
        guard supported, let preflight = symbol("TCCAccessPreflight", as: Preflight.self) else {
            return "unknown"
        }
        // The same answers TCC gives for every service: 0 allowed, 1 refused, else not asked yet.
        switch preflight(service, nil) {
        case 0: return "granted"
        case 1: return "denied"
        default: return "not_asked"
        }
    }

    /// Shows macOS's prompt when it was never answered, without waiting for the answer: the window
    /// reads again every few seconds. A refused or allowed one shows nothing.
    static func request() {
        guard supported, status() == "not_asked",
              let request = symbol("TCCAccessRequest", as: Request.self) else { return }
        request(service, nil) { _ in }
    }
}
