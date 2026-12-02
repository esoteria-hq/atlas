// The helper's monotonic clock in nanoseconds (QueryPerformanceCounter, the clock Electron's
// performance.now reads): what key events' `at_ns` and `clock`'s `now_ns` read.
using System.Diagnostics;

internal static class Clock
{
    public static long NowNs() => (long)((Int128)Stopwatch.GetTimestamp() * 1_000_000_000 / Stopwatch.Frequency);
}
