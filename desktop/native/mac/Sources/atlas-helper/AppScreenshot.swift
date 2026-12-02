// `app-screenshot`: one app's window, even behind others, drawn into the 1280×800 canvas app-* coordinates are in.
import ApplicationServices
import CoreGraphics

enum AppScreenshot {
    static func take(pid: pid_t, window id: Int?) throws -> [String: Any] {
        _ = try AppTarget.app(pid)
        let window = try AppWindow.resolve(pid: pid, id: id)
        guard CGPreflightScreenCaptureAccess() else { throw Refusal("screen_recording_denied") }
        let drawn = CGSize(
            width: (window.frame.width * window.scale).rounded(),
            height: (window.frame.height * window.scale).rounded())
        guard let jpeg = WindowPicture.canvas(window.number, canvas: AppWindow.canvas, drawn: drawn)
        else { throw Refusal("capture_failed") }
        return [
            "ok": true,
            "image": ["media_type": "image/jpeg", "data": jpeg.base64EncodedString()],
            "width": Int(AppWindow.canvas.width), "height": Int(AppWindow.canvas.height),
            "window": window.described, "scale": window.scale,
        ]
    }
}
