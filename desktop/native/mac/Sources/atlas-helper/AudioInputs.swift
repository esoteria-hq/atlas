// Available microphones and the ordered choices used by meeting capture.
import AVFoundation
import Foundation

enum AudioInputs {
    static func devices() -> [AVCaptureDevice] {
        AVCaptureDevice.devices(for: .audio).filter { $0.isConnected }
    }
    static func reply() -> [String: Any] {
        let current = AVCaptureDevice.default(for: .audio)?.uniqueID
        return ["ok": true, "devices": devices().map {
            ["id": $0.uniqueID, "name": $0.localizedName, "isDefault": $0.uniqueID == current] as [String: Any]
        }]
    }
    static func parse(_ value: String) -> [String?]? {
        guard let raw = try? JSONSerialization.jsonObject(with: Data(value.utf8)),
              let items = raw as? [Any], items.count <= 16 else { return nil }
        var result: [String?] = []
        for item in items {
            if item is NSNull { result.append(nil) }
            else if let name = item as? String, !name.isEmpty, name.count <= 500 { result.append(name) }
            else { return nil }
        }
        return result.isEmpty ? [nil] : result
    }
    static func candidates(_ order: [String?]) -> [String] {
        let available = devices()
        let current = AVCaptureDevice.default(for: .audio)?.uniqueID
        var result: [String] = []
        for name in order {
            let matches = name.map { chosen in available.filter { $0.localizedName == chosen } }
            let uid = matches == nil ? current : (matches?.count == 1 ? matches?.first?.uniqueID : nil)
            if let uid, !result.contains(uid) { result.append(uid) }
        }
        return result
    }
}
