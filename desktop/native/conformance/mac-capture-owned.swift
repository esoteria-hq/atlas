// An explicitly activated, disposable window for real Capture proof. No other app is read.
import AppKit

final class CaptureFixture: NSObject, NSApplicationDelegate {
    var window: NSWindow!

    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(
            contentRect: NSRect(x: 120, y: 120, width: 640, height: 400),
            styleMask: [.titled, .closable], backing: .buffered, defer: false)
        let text = NSTextField(labelWithString: "Atlas owned capture fixture — no user data")
        text.frame = NSRect(x: 30, y: 180, width: 580, height: 40)
        window.contentView?.addSubview(text)
        show(privateWindow: true)
        Thread.detachNewThread {
            while let command = readLine() {
                DispatchQueue.main.sync { self.show(privateWindow: command == "private") }
            }
            DispatchQueue.main.async { NSApp.terminate(nil) }
        }
    }

    func show(privateWindow: Bool) {
        window.title = privateWindow ? "Atlas capture fixture (Incognito)" : "Atlas public capture fixture"
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        let current = NSRunningApplication.current
        let ready: [String: Any] = [
            "pid": Int(current.processIdentifier),
            "window_id": window.windowNumber,
            "app": current.localizedName ?? ProcessInfo.processInfo.processName,
        ]
        let line = try! JSONSerialization.data(withJSONObject: ready)
        print(String(decoding: line, as: UTF8.self))
        fflush(stdout)
    }
}

let app = NSApplication.shared
let delegate = CaptureFixture()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
