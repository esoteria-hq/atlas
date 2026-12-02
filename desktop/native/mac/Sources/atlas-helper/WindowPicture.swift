// One window's picture by `screencapture -l` and its window id, as JPEG: scaled to a 1400 px longest edge, or drawn into the app-* canvas.
//
// The macOS 13 target rules out the in-process APIs: CGWindowListCreateImage is obsoleted in the
// macOS 15 SDK, and ScreenCaptureKit's one-shot SCScreenshotManager needs macOS 14. A capture by
// window id holds that window only, so nothing above it (the capsule) is in the picture.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

enum WindowPicture {
    static let longestEdge = 1400
    private static let jpegQuality = 0.8
    private static let captureTimeout: DispatchTimeInterval = .seconds(5)

    /// The window server's id for the window Accessibility chose, matched by owner and frame:
    /// both read global top-left points (old Atlas ADR-762). Needs no grant.
    static func windowNumber(pid: pid_t, frame: CGRect) -> CGWindowID? {
        let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] ?? []
        for info in list where (info[kCGWindowOwnerPID as String] as? Int) == Int(pid) {
            guard
                let bounds = (info[kCGWindowBounds as String] as? NSDictionary).flatMap({
                    CGRect(dictionaryRepresentation: $0 as CFDictionary)
                }),
                let number = info[kCGWindowNumber as String] as? Int,
                abs(bounds.minX - frame.minX) <= 1, abs(bounds.minY - frame.minY) <= 1,
                abs(bounds.width - frame.width) <= 1, abs(bounds.height - frame.height) <= 1
            else { continue }
            return CGWindowID(number)
        }
        return nil
    }

    /// JPEG bytes, or nil when screencapture fails or hangs. Needs Screen Recording.
    static func take(_ window: CGWindowID) -> Data? {
        png(of: window, then: jpeg(from:))
    }

    /// The window drawn `drawn` large at the top-left of a `canvas`-sized picture, the rest
    /// black, as JPEG; nil as `take`. Needs Screen Recording.
    static func canvas(_ window: CGWindowID, canvas: CGSize, drawn: CGSize) -> Data? {
        png(of: window) { file in
            guard
                let source = CGImageSourceCreateWithURL(file as CFURL, nil),
                let image = CGImageSourceCreateImageAtIndex(source, 0, nil),
                let space = CGColorSpace(name: CGColorSpace.sRGB),
                let context = CGContext(
                    data: nil, width: Int(canvas.width), height: Int(canvas.height),
                    bitsPerComponent: 8, bytesPerRow: 0, space: space,
                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
            else { return nil }
            context.setFillColor(CGColor(gray: 0, alpha: 1))
            context.fill(CGRect(origin: .zero, size: canvas))
            context.interpolationQuality = .high
            // The context's origin is its bottom-left.
            let top = canvas.height - drawn.height
            context.draw(image, in: CGRect(origin: CGPoint(x: 0, y: top), size: drawn))
            return context.makeImage().flatMap(encode)
        }
    }

    /// PNG first so the picture is compressed once, as the JPEG `read` makes of it.
    private static func png(of window: CGWindowID, then read: (URL) -> Data?) -> Data? {
        let file = FileManager.default.temporaryDirectory
            .appendingPathComponent("atlas-capture-\(UUID().uuidString).png")
        defer { try? FileManager.default.removeItem(at: file) }
        guard screencapture(["-x", "-o", "-r", "-t", "png", "-l\(window)", file.path]) else {
            return nil
        }
        return read(file)
    }

    private static func screencapture(_ arguments: [String]) -> Bool {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        process.arguments = arguments
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        // Not waitUntilExit: it spins the main run loop, and the next request would answer first.
        let exited = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in exited.signal() }
        guard (try? process.run()) != nil else { return false }
        guard exited.wait(timeout: .now() + captureTimeout) == .success else {
            process.terminate()
            return false
        }
        return process.terminationStatus == 0
    }

    private static func jpeg(from file: URL) -> Data? {
        guard
            let source = CGImageSourceCreateWithURL(file as CFURL, nil),
            let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil)
                as? [CFString: Any],
            let width = properties[kCGImagePropertyPixelWidth] as? Int,
            let height = properties[kCGImagePropertyPixelHeight] as? Int
        else { return nil }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: min(longestEdge, max(width, height)),
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
        else { return nil }
        return encode(image)
    }

    private static func encode(_ image: CGImage) -> Data? {
        let data = NSMutableData()
        guard
            let destination = CGImageDestinationCreateWithData(
                data, UTType.jpeg.identifier as CFString, 1, nil)
        else { return nil }
        let quality = [kCGImageDestinationLossyCompressionQuality: jpegQuality] as CFDictionary
        CGImageDestinationAddImage(destination, image, quality)
        return CGImageDestinationFinalize(destination) ? data as Data : nil
    }
}
