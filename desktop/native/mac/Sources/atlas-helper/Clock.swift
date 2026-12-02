// The helper's monotonic clock, in nanoseconds: what key events' `at_ns` and `clock`'s `now_ns` read.
import CoreGraphics
import Foundation

enum Clock {
    static func nowNs() -> UInt64 { clock_gettime_nsec_np(CLOCK_UPTIME_RAW) }

    /// A tapped event's own time on that clock: its timestamp is CLOCK_UPTIME_RAW nanoseconds
    /// (measured on Apple silicon, macOS 26: a posted event read 0.16 ms old). Nil for an event
    /// nothing stamped.
    static func ns(of event: CGEvent) -> UInt64? { event.timestamp == 0 ? nil : event.timestamp }

    /// A key event's line, with `at_ns` when its event carries a time.
    static func line(_ fields: [String: Any], at event: CGEvent?) -> [String: Any] {
        guard let at = event.flatMap(ns(of:)) else { return fields }
        return fields.merging(["at_ns": at]) { _, new in new }
    }
}
