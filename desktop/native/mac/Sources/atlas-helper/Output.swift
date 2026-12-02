// One JSON object per stdout line, unbuffered: stdout is a pipe, and a buffered event is a dead key.
import Foundation

enum Output {
    static func line(_ object: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
        FileHandle.standardOutput.write(data + Data("\n".utf8))
    }
}

func failure(_ code: String) -> [String: Any] {
    ["ok": false, "error": code]
}

/// A window's frame as the wire carries it: `{x, y, width, height}` in global points, top-left
/// origin (`capture`'s `bounds`, `frontmost`'s `window_bounds`).
func wireBounds(_ frame: CGRect) -> [String: Double] {
    ["x": Double(frame.minX), "y": Double(frame.minY), "width": Double(frame.width), "height": Double(frame.height)]
}
