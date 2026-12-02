// Compose's picture of a window, by window id, while an always-on-top window covers half of it, as
// the capsule does: the picture holds the window alone, whether the cover hides from recordings or
// not, while the screen's own picture (what a recording sees) shows an unprotected cover.
import AppKit

let red = NSColor(srgbRed: 1, green: 0, blue: 0, alpha: 1)
let blue = NSColor(srgbRed: 0, green: 0, blue: 1, alpha: 1)
let evidence = CommandLine.arguments.dropFirst().first.map { URL(fileURLWithPath: $0) }

func finish(_ fields: [String: Any]) -> Never {
    let line = try! JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys])
    print(String(decoding: line, as: UTF8.self))
    exit(0)
}

func panel(_ frame: NSRect, _ color: NSColor, level: NSWindow.Level) -> NSWindow {
    let window = NSWindow(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
    window.backgroundColor = color
    window.isOpaque = true
    window.hasShadow = false
    window.ignoresMouseEvents = true
    window.level = level
    window.collectionBehavior = [.canJoinAllSpaces, .stationary]
    return window
}

/// Red, green and blue at a point a share of the way across and down a picture, 0 to 255.
func color(in image: CGImage, x: Double, y: Double) -> [Int] {
    var pixel = [UInt8](repeating: 0, count: 4)
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    let context = CGContext(
        data: &pixel, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4, space: space,
        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    let px = Double(image.width) * x, py = Double(image.height) * (1 - y)
    context.draw(image, in: CGRect(x: -px, y: -py, width: Double(image.width), height: Double(image.height)))
    return pixel.prefix(3).map(Int.init)
}

func image(_ data: Data) -> CGImage? {
    CGImageSourceCreateWithData(data as CFData, nil).flatMap { CGImageSourceCreateImageAtIndex($0, 0, nil) }
}

/// What a screen recording sees in `rect` (global top-left points): every window there, composited.
func screen(_ rect: CGRect, keep name: String) -> CGImage? {
    let file = FileManager.default.temporaryDirectory.appendingPathComponent("atlas-covered-\(UUID()).png")
    defer { try? FileManager.default.removeItem(at: file) }
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    process.arguments = ["-x", "-R\(Int(rect.minX)),\(Int(rect.minY)),\(Int(rect.width)),\(Int(rect.height))", file.path]
    try? process.run()
    process.waitUntilExit()
    guard let data = try? Data(contentsOf: file) else { return nil }
    if let evidence { try? data.write(to: evidence.appendingPathComponent(name)) }
    return image(data)
}

let isRed = { (c: [Int]) in c[0] > 200 && c[2] < 60 }
let isBlue = { (c: [Int]) in c[2] > 200 && c[0] < 60 }

@main
enum CoveredCapture {
    static func main() {
        guard CGPreflightScreenCaptureAccess() else {
            finish(["skip": "this terminal has no Screen Recording grant"])
        }
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        app.finishLaunching()
        let top = NSScreen.screens[0].frame.height
        let globalFrame = CGRect(x: 160, y: 160, width: 320, height: 200)
        let frame = NSRect(x: 160, y: top - globalFrame.maxY, width: 320, height: 200)
        let window = panel(frame, red, level: .floating)
        let cover = NSRect(x: frame.minX, y: frame.minY, width: frame.width / 2, height: frame.height)
        let capsule = panel(cover, blue, level: .screenSaver)
        window.orderFrontRegardless()

        var results: [String: Any] = [:]
        var failures: [String] = []
        for (mode, sharing) in [("unprotected", NSWindow.SharingType.readOnly), ("protected", .none)] {
            capsule.sharingType = sharing
            capsule.orderFrontRegardless()
            RunLoop.main.run(until: Date().addingTimeInterval(0.6))
            guard let number = WindowPicture.windowNumber(pid: getpid(), frame: globalFrame) else {
                finish(["error": "the window list has no window at \(globalFrame)"])
            }
            if number != CGWindowID(window.windowNumber) {
                failures.append("\(mode): the window list's \(number) is not the fixture's")
            }
            guard let jpeg = WindowPicture.take(number), let picture = image(jpeg) else {
                finish(["error": "screencapture -l took no picture"])
            }
            if let evidence { try? jpeg.write(to: evidence.appendingPathComponent("compose-picture-\(mode).jpg")) }
            guard let seen = screen(globalFrame, keep: "screen-\(mode).png") else {
                finish(["error": "screencapture -R took no picture"])
            }
            let covered = color(in: picture, x: 0.25, y: 0.5)
            let open = color(in: picture, x: 0.75, y: 0.5)
            let recorded = color(in: seen, x: 0.25, y: 0.5)
            results[mode] = ["compose_covered": covered, "compose_open": open, "screen_covered": recorded]
            if !isRed(covered) || !isRed(open) {
                failures.append("\(mode): Compose's picture holds the cover (\(covered), \(open))")
            }
            if mode == "unprotected" && !isBlue(recorded) {
                failures.append("unprotected: the screen's picture lacks the cover \(recorded)")
            }
            if mode == "protected" && isBlue(recorded) {
                failures.append("protected: the screen's picture shows the cover \(recorded)")
            }
        }
        results["failures"] = failures
        finish(results)
    }
}
