// A throwaway app for the app-* conformance checks: a field, a password, a button, a long text, behind every other window.
//
// It never activates, and its window joins every Space (a full-screen one too) ordered behind the
// rest, so the checks drive an app in the background the way Atlas does, out of the user's way.
// With --front=<field> it comes to the front instead, as the app a user speaks over is, the caret in
// that field: AXTextField, AXTextArea, password or code. With --front=slow the caret is in the text,
// which takes longer to draw its first emoji than macOS waits for an app's answer.
// It prints "ready" once its window is up and quits when stdin closes.
import AppKit

final class Fixture: NSObject, NSApplicationDelegate, NSTextStorageDelegate {
    var window: NSWindow!
    let label = NSTextField(labelWithString: "Pressed 0")
    let moving = NSButton(title: "Move", target: nil, action: nil)
    var presses = 0

    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(
            contentRect: NSRect(x: 120, y: 120, width: 640, height: 400),
            styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        window.title = "Atlas conformance fixture"
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        let field = NSTextField(frame: NSRect(x: 20, y: 350, width: 300, height: 24))
        field.placeholderString = "Type here"
        field.setAccessibilityIdentifier("field")
        let secret = NSSecureTextField(frame: NSRect(x: 20, y: 314, width: 300, height: 24))
        secret.stringValue = "fixture-password"
        let button = NSButton(title: "Count", target: self, action: #selector(press))
        button.frame = NSRect(x: 340, y: 348, width: 100, height: 28)
        label.frame = NSRect(x: 460, y: 352, width: 160, height: 20)
        moving.target = self
        moving.action = #selector(moveButton)
        moving.frame = NSRect(x: 340, y: 312, width: 80, height: 28)
        let disabled = NSButton(title: "Disabled", target: self, action: #selector(press))
        disabled.isEnabled = false
        disabled.frame = NSRect(x: 444, y: 312, width: 96, height: 28)
        let box = NSButton(checkboxWithTitle: "Flag", target: nil, action: nil)
        box.frame = NSRect(x: 548, y: 312, width: 72, height: 28)
        let scroll = NSScrollView(frame: NSRect(x: 20, y: 20, width: 600, height: 280))
        scroll.hasVerticalScroller = true
        let text = NSTextView(frame: scroll.bounds)
        text.string = (0..<300).map { "Atlas conformance line \($0)" }.joined(separator: "\n")
        text.isVerticallyResizable = true
        text.autoresizingMask = [.width]
        scroll.documentView = text
        for view in [field, secret, button, label, scroll, moving, disabled, box] as [NSView] {
            window.contentView?.addSubview(view)
        }
        let front = CommandLine.arguments.contains { $0.hasPrefix("--front") }
        if front {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        } else {
            window.orderBack(nil)
        }
        // A field that asks for a code looks ordinary but for its words.
        if CommandLine.arguments.contains("--front=code") { field.placeholderString = "One-time code" }
        if CommandLine.arguments.contains("--front=slow") { text.textStorage?.delegate = self }
        let first = ["--front=AXTextArea": text, "--front=slow": text, "--front=password": secret]
            as [String: NSView]
        window.makeFirstResponder(CommandLine.arguments.compactMap { first[$0] }.first ?? field)
        print("ready", ProcessInfo.processInfo.processIdentifier)
        fflush(stdout)
        Thread.detachNewThread {
            while readLine() != nil {}
            DispatchQueue.main.async { NSApp.terminate(nil) }
        }
    }

    func textStorage(
        _ storage: NSTextStorage, didProcessEditing _: NSTextStorageEditActions,
        range _: NSRange, changeInLength _: Int
    ) {
        if storage.string.contains("👋") { Thread.sleep(forTimeInterval: 1.5) }
    }

    @objc func moveButton() { moving.frame.origin.x += 12 }

    @objc func press() {
        presses += 1
        label.stringValue = "Pressed \(presses)"
    }
}

let app = NSApplication.shared
let delegate = Fixture()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
