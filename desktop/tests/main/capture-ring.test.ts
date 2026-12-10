// The ring around the window Compose photographed (ported from old Atlas
// dictation/capture-flash.ts).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CaptureRing, ringFrame } from "../../src/main/compose/capture-ring";

class FakeRingWindow {
  readonly opacities: number[] = [];
  readonly bounds: { x: number; y: number; width: number; height: number }[] = [];
  shown = false;
  hidden = false;
  destroyed = false;

  constructor(initial: { x: number; y: number; width: number; height: number }) {
    this.bounds.push(initial);
  }

  setOpacity = (value: number) => this.opacities.push(value);
  setBounds = (next: { x: number; y: number; width: number; height: number }) => {
    this.bounds.push(next);
  };
  hide = () => {
    this.hidden = true;
  };
  showInactive = () => {
    this.shown = true;
    this.hidden = false;
  };
  destroy = () => {
    this.destroyed = true;
  };
  isDestroyed = () => this.destroyed;
}

function ring() {
  const windows: FakeRingWindow[] = [];
  const captureRing = new CaptureRing({
    createWindow: (bounds) => {
      const window = new FakeRingWindow(bounds);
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

  it("shows without focus, holds, then fades away and parks for reuse", async () => {
    const { captureRing, windows } = ring();

    captureRing.show({ x: 100, y: 50, width: 800, height: 600 });
    const shown = windows[0]?.shown;
    await vi.advanceTimersByTimeAsync(499);
    const heldOpacities = [...(windows[0]?.opacities ?? [])];
    await vi.advanceTimersByTimeAsync(400);

    expect(shown).toBe(true);
    expect(heldOpacities).toEqual([]);
    expect(windows[0]?.opacities.at(-1)).toBe(0);
    expect(windows[0]?.hidden).toBe(true);
    expect(windows[0]?.destroyed).toBe(false);
  });

  it("reuses the parked window with new bounds and restarts its hold on a newer picture", async () => {
    const { captureRing, windows } = ring();
    const first = { x: 0, y: 0, width: 400, height: 300 };
    const second = { x: 500, y: 0, width: 400, height: 300 };

    captureRing.show(first);
    await vi.advanceTimersByTimeAsync(300);
    captureRing.show(second);
    await vi.advanceTimersByTimeAsync(499);

    expect(windows).toHaveLength(1);
    expect(windows[0]?.bounds).toEqual([first, second]);
    expect(windows[0]?.hidden).toBe(false);
    expect(windows[0]?.opacities).toEqual([1]);

    await vi.advanceTimersByTimeAsync(400);
    expect(windows[0]?.hidden).toBe(true);
    expect(windows[0]?.destroyed).toBe(false);
  });
});
