// Samples renderer long-animation-frame (or longtask fallback) stalls into `desktop.long_frame`
// beats, rate-limited by entry timestamps with zero timers.
import { useEffect } from "react";

export interface ObservedFrameEntry {
  readonly duration: number;
  readonly startTime: number;
  readonly blockingDuration?: number;
}

interface FrameObserverLike {
  observe(options: { type: string; buffered?: boolean }): void;
  disconnect(): void;
}

export interface FrameObserverCtor {
  new (
    callback: (list: { getEntries(): readonly ObservedFrameEntry[] }) => void,
  ): FrameObserverLike;
  readonly supportedEntryTypes?: readonly string[];
}

interface LongFrameOptions {
  /** Minimum frame duration (ms) counted as a stall. */
  thresholdMs?: number;
  /** Minimum gap (ms) between emitted summary beats. */
  windowMs?: number;
  /** Current renderer route name for context. */
  route?: () => string;
  /** Observer implementation override for tests. */
  Observer?: FrameObserverCtor | null;
}

const DEFAULT_THRESHOLD_MS = 100;
const DEFAULT_WINDOW_MS = 10_000;

function pickEntryType(Observer: FrameObserverCtor): "long-animation-frame" | "longtask" | null {
  const supported = Observer.supportedEntryTypes;
  if (!Array.isArray(supported)) return "longtask";
  if (supported.includes("long-animation-frame")) return "long-animation-frame";
  if (supported.includes("longtask")) return "longtask";
  return null;
}

function defaultObserver(): FrameObserverCtor | null {
  if (typeof PerformanceObserver !== "function") return null;
  const Native = PerformanceObserver;
  class BrowserFrameObserver implements FrameObserverLike {
    static readonly supportedEntryTypes = Native.supportedEntryTypes;
    private readonly inner: PerformanceObserver;
    constructor(callback: (list: { getEntries(): readonly ObservedFrameEntry[] }) => void) {
      this.inner = new Native((list) =>
        callback({
          getEntries: () =>
            list.getEntries().map((entry) => ({
              duration: entry.duration,
              startTime: entry.startTime,
              ...("blockingDuration" in entry && typeof entry.blockingDuration === "number"
                ? { blockingDuration: entry.blockingDuration }
                : {}),
            })),
        }),
      );
    }
    observe(options: { type: string; buffered?: boolean }) {
      this.inner.observe(options);
    }
    disconnect() {
      this.inner.disconnect();
    }
  }
  return BrowserFrameObserver;
}

/** Observes renderer frame stalls and emits compact rate-limited summary strings. */
export function observeLongFrames(
  onSample: (detail: string) => void,
  options: LongFrameOptions = {},
): () => void {
  const Observer = options.Observer !== undefined ? options.Observer : defaultObserver();
  if (!Observer) return () => undefined;
  const entryType = pickEntryType(Observer);
  if (!entryType) return () => undefined;

  const thresholdMs = options.thresholdMs ?? DEFAULT_THRESHOLD_MS;
  const windowMs = options.windowMs ?? DEFAULT_WINDOW_MS;
  const kind = entryType === "long-animation-frame" ? "loaf" : "longtask";
  let lastSentAt = -Infinity;
  let frames = 0;
  let maxMs = 0;
  let totalMs = 0;
  let blockingMs = 0;

  const observer = new Observer((list) => {
    let latestStart = -Infinity;
    for (const entry of list.getEntries()) {
      if (!Number.isFinite(entry.duration) || entry.duration < thresholdMs) continue;
      frames += 1;
      maxMs = Math.max(maxMs, entry.duration);
      totalMs += entry.duration;
      if (typeof entry.blockingDuration === "number" && Number.isFinite(entry.blockingDuration)) {
        blockingMs += entry.blockingDuration;
      }
      if (Number.isFinite(entry.startTime)) latestStart = Math.max(latestStart, entry.startTime);
    }
    if (frames === 0) return;
    if (latestStart - lastSentAt < windowMs) return;
    const route = options.route?.() ?? "unknown";
    const parts = [
      `kind=${kind}`,
      `frames=${frames}`,
      `max_ms=${Math.round(maxMs)}`,
      `total_ms=${Math.round(totalMs)}`,
      ...(blockingMs > 0 ? [`blocking_ms=${Math.round(blockingMs)}`] : []),
      `route=${route}`,
    ];
    lastSentAt = latestStart;
    frames = 0;
    maxMs = 0;
    totalMs = 0;
    blockingMs = 0;
    onSample(parts.join(" "));
  });

  try {
    observer.observe({ type: entryType, buffered: false });
  } catch {
    return () => undefined;
  }
  return () => observer.disconnect();
}

/** Reports sampled main-window long frames to main's `desktop.beats` pipeline while mounted. */
export function useLongFrames(route: () => string): void {
  useEffect(() => {
    const report = window.atlas.mainWindow.longFrame;
    if (!report) return;
    return observeLongFrames(report, { route });
  }, [route]);
}
