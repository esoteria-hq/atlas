// The ring around the window Compose photographed (old Atlas dictation/capture-flash.ts, ADR-288):
// drawn just outside the window and inside its display, shown without taking focus, a pulse that
// holds then fades and is gone, and the newest picture's ring the only one.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CaptureRing, ringFrame } from "../../src/main/compose/capture-ring";

class FakeRingWindow {
  readonly opacities: number[] = [];
  shown = false;
  destroyed = false;
  setOpacity = (value: number) => this.opacities.push(value);
  showInactive = () => {
    this.shown = true;
  };
  destroy = () => {
    this.destroyed = true;
  };
  isDestroyed = () => this.destroyed;
}

function ring() {
  const windows: FakeRingWindow[] = [];
  const captureRing = new CaptureRing({
    createWindow: () => {
      const window = new FakeRingWindow();
      windows.push(window);
      return window;
    },
  });
  return { captureRing, windows };
}

describe("the ring around the photographed window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("sits 8 points outside the window, kept on its display", () => {
    const window = { x: 100, y: 50, width: 800, height: 600 };
    const maximized = { x: 0, y: 25, width: 1440, height: 875 };
    const display = { x: 0, y: 0, width: 1440, height: 900 };

    expect(ringFrame(window, display)).toEqual({ x: 92, y: 42, width: 816, height: 616 });
    expect(ringFrame(maximized, display)).toEqual({ x: 0, y: 17, width: 1440, height: 883 });
  });

  it("shows without focus, holds, then fades away and is gone", async () => {
    const { captureRing, windows } = ring();

    captureRing.show({ x: 100, y: 50, width: 800, height: 600 });
    const shown = windows[0]?.shown;
    // Held 500 ms, then faded over 300 ms (FIX-SPEC-PILL P12).
    await vi.advanceTimersByTimeAsync(499);
    const heldOpacities = [...(windows[0]?.opacities ?? [])];
    await vi.advanceTimersByTimeAsync(400);

    expect(shown).toBe(true);
    expect(heldOpacities).toEqual([]);
    expect(windows[0]?.opacities.at(-1)).toBe(0);
    expect(windows[0]?.destroyed).toBe(true);
  });

  it("a newer picture's ring replaces the one still showing", async () => {
    const { captureRing, windows } = ring();

    captureRing.show({ x: 0, y: 0, width: 400, height: 300 });
    await vi.advanceTimersByTimeAsync(300);
    captureRing.show({ x: 500, y: 0, width: 400, height: 300 });
    await vi.advanceTimersByTimeAsync(500);

    expect(windows[0]?.destroyed).toBe(true);
    expect(windows[1]?.destroyed).toBe(false);
  });
});
