// The trackpad's swipe: one gesture is at most one move, a scroll is never a swipe, and natural
// scrolling's fingers-right (negative deltaX) is Back. Ported from old Atlas tests/swipe_nav.test.ts.
import { describe, expect, it } from "vitest";
import {
  createSwipeTracker,
  SWIPE_GAP_MS,
  SWIPE_THRESHOLD_PX,
  type SwipeEvent,
} from "../../src/renderer/app/shell/swipe";

const wheel = (timeStamp: number, deltaX: number, deltaY = 0): SwipeEvent => ({
  deltaX,
  deltaY,
  timeStamp,
  defaultPrevented: false,
  target: null,
});

function tracker() {
  const moves: string[] = [];
  const track = createSwipeTracker({
    back: () => moves.push("back"),
    forward: () => moves.push("forward"),
  });
  /** Wheel events 16ms apart from `start`; returns the last one's time. */
  const burst = (start: number, deltas: readonly (readonly [number, number?])[]) => {
    let t = start;
    for (const [dx, dy] of deltas) {
      t += 16;
      track(wheel(t, dx, dy));
    }
    return t;
  };
  return { moves, track, burst };
}

describe("the swipe", () => {
  it("a swipe right is Back exactly once, momentum included", () => {
    const { moves, burst } = tracker();
    burst(1000, [[-20], [-40], [-60], [-50], [-30], [-20], [-10], [-5], [-2]]);
    expect(moves).toEqual(["back"]);
  });

  it("a swipe left is forward", () => {
    const { moves, burst } = tracker();
    burst(1000, [[30], [60], [60], [40]]);
    expect(moves).toEqual(["forward"]);
  });

  it("a vertical scroll with sideways jitter never moves", () => {
    const { moves, burst } = tracker();
    burst(
      1000,
      Array.from({ length: 40 }, () => [-8, -60] as const),
    );
    expect(moves).toEqual([]);
  });

  it("a diagonal where vertical still dominates never moves", () => {
    const { moves, burst } = tracker();
    burst(
      1000,
      Array.from({ length: 10 }, () => [-40, -30] as const),
    );
    expect(moves).toEqual([]);
  });

  it("two small nudges a gap apart stay two gestures that go nowhere", () => {
    const { moves, track } = tracker();
    track(wheel(1000, -SWIPE_THRESHOLD_PX / 2));
    track(wheel(1000 + SWIPE_GAP_MS, -SWIPE_THRESHOLD_PX / 2));
    expect(moves).toEqual([]);
  });

  it("after the gap a second swipe moves again", () => {
    const { moves, burst } = tracker();
    const end = burst(1000, [[-60], [-60], [-60]]);
    burst(end + SWIPE_GAP_MS, [[-60], [-60], [-60]]);
    expect(moves).toEqual(["back", "back"]);
  });

  it("yields to a surface that already took the wheel", () => {
    const { moves, track } = tracker();
    for (let t = 1016; t < 1016 + 6 * 16; t += 16) {
      track({ ...wheel(t, -60), defaultPrevented: true });
    }
    expect(moves).toEqual([]);
  });

  it("a long scroll down and back up with sideways drift is still a scroll", () => {
    const { moves, burst } = tracker();
    const down = Array.from({ length: 100 }, () => [-1.5, 30] as const);
    const up = Array.from({ length: 100 }, () => [-1.5, -30] as const);
    burst(1000, [...down, ...up]);
    expect(moves).toEqual([]);
  });

  it("a real swipe after a scroll, once the gap has passed, still moves", () => {
    const { moves, burst } = tracker();
    const end = burst(
      1000,
      Array.from({ length: 40 }, () => [-1, 40] as const),
    );
    burst(end + SWIPE_GAP_MS + 1, [
      [-40, 2],
      [-60, 2],
      [-60, 2],
      [-20, 2],
    ]);
    expect(moves).toEqual(["back"]);
  });
});
