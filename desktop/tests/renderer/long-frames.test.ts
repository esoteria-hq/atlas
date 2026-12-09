// Tests for renderer long-animation-frame / longtask telemetry sampling.
import { describe, expect, it } from "vitest";
import {
  type FrameObserverCtor,
  type ObservedFrameEntry,
  observeLongFrames,
} from "../../src/renderer/lib/use-long-frames";

function fakeObserverCtor(supported: readonly string[]) {
  let activeCallback: ((list: { getEntries(): readonly ObservedFrameEntry[] }) => void) | null =
    null;
  let observedType: string | null = null;
  let disconnected = false;

  class FakeObserver {
    static readonly supportedEntryTypes = supported;
    constructor(callback: (list: { getEntries(): readonly ObservedFrameEntry[] }) => void) {
      activeCallback = callback;
    }
    observe(options: { type: string }) {
      observedType = options.type;
    }
    disconnect() {
      disconnected = true;
    }
  }

  return {
    Ctor: FakeObserver as unknown as FrameObserverCtor,
    emit: (entries: ObservedFrameEntry[]) => activeCallback?.({ getEntries: () => entries }),
    observedType: () => observedType,
    disconnected: () => disconnected,
  };
}

describe("observeLongFrames", () => {
  it("prefers long-animation-frame, filters short frames, and rate-limits summaries", () => {
    const fake = fakeObserverCtor(["longtask", "long-animation-frame"]);
    const samples: string[] = [];
    let route = "home";
    const stop = observeLongFrames((detail) => samples.push(detail), {
      thresholdMs: 100,
      windowMs: 10_000,
      route: () => route,
      Observer: fake.Ctor,
    });

    expect(fake.observedType()).toBe("long-animation-frame");

    fake.emit([{ duration: 40, startTime: 1_000 }]);
    expect(samples).toEqual([]);

    fake.emit([
      { duration: 150, startTime: 2_000, blockingDuration: 100 },
      { duration: 120, startTime: 2_300, blockingDuration: 70 },
    ]);
    expect(samples).toEqual([
      "kind=loaf frames=2 max_ms=150 total_ms=270 blocking_ms=170 route=home",
    ]);

    // Within 10s window: buffered until the next entry passes the window.
    route = "settings";
    fake.emit([{ duration: 140, startTime: 5_000, blockingDuration: 90 }]);
    expect(samples).toHaveLength(1);

    fake.emit([{ duration: 210, startTime: 13_000, blockingDuration: 160 }]);
    expect(samples).toEqual([
      "kind=loaf frames=2 max_ms=150 total_ms=270 blocking_ms=170 route=home",
      "kind=loaf frames=2 max_ms=210 total_ms=350 blocking_ms=250 route=settings",
    ]);

    stop();
    expect(fake.disconnected()).toBe(true);
  });

  it("falls back to longtask when long-animation-frame is unsupported", () => {
    const fake = fakeObserverCtor(["longtask"]);
    const samples: string[] = [];
    const stop = observeLongFrames((detail) => samples.push(detail), {
      thresholdMs: 100,
      windowMs: 1_000,
      route: () => "session",
      Observer: fake.Ctor,
    });

    expect(fake.observedType()).toBe("longtask");
    fake.emit([{ duration: 185, startTime: 1_500 }]);
    expect(samples).toEqual(["kind=longtask frames=1 max_ms=185 total_ms=185 route=session"]);
    stop();
  });
});
