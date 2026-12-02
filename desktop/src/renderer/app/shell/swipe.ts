// Two fingers retrace where the rep has been (old Atlas apps/desktop/src/renderer/lib/swipe-nav.ts): a swipe
// right is Back, left is forward, the way a browser's swipe works. macOS delivers a swipe as a
// burst of wheel deltas plus a long momentum tail, so events chain into one gesture while the
// gaps between them stay short, and one gesture fires at most one move. Natural scrolling makes
// fingers moving right arrive as negative deltaX: the back sign, as in Safari.

export interface SwipeEvent {
  deltaX: number;
  deltaY: number;
  timeStamp: number;
  defaultPrevented: boolean;
  target: EventTarget | null;
}

/** Silence (ms) that ends one gesture and lets the next begin. */
export const SWIPE_GAP_MS = 300;
/** Sideways travel (px) that commits the move. */
export const SWIPE_THRESHOLD_PX = 140;
/** Sideways travel must beat vertical travel by this factor, or it's a scroll. */
export const SWIPE_DOMINANCE = 2;

export function createSwipeTracker(moves: {
  back: () => void;
  forward: () => void;
}): (event: SwipeEvent) => void {
  let sideways = 0;
  // Vertical travel is distance, not displacement: a scroll down and back up must not cancel out
  // while a little sideways drift adds up into a swipe.
  let vertical = 0;
  let lastAt = Number.NEGATIVE_INFINITY;
  let fired = false;
  let yielded = false;
  let checkedTarget = false;

  return (event) => {
    // A surface that took the wheel for itself has spoken.
    if (event.defaultPrevented) return;
    if (event.timeStamp - lastAt >= SWIPE_GAP_MS) {
      sideways = 0;
      vertical = 0;
      fired = false;
      yielded = false;
      checkedTarget = false;
    }
    lastAt = event.timeStamp;
    sideways += event.deltaX;
    vertical += Math.abs(event.deltaY);
    if (fired || yielded) return;
    if (Math.abs(sideways) < SWIPE_THRESHOLD_PX) return;
    if (Math.abs(sideways) < SWIPE_DOMINANCE * vertical) return;
    if (!checkedTarget) {
      // A surface that scrolls sideways itself (a wide table) owns its horizontal wheel.
      checkedTarget = true;
      if (scrollsSideways(event.target)) {
        yielded = true;
        return;
      }
    }
    fired = true;
    if (sideways < 0) moves.back();
    else moves.forward();
  };
}

function scrollsSideways(target: EventTarget | null): boolean {
  if (typeof Element === "undefined" || !(target instanceof Element)) return false;
  for (let el: Element | null = target; el && el !== document.body; el = el.parentElement) {
    if (el.scrollWidth > el.clientWidth + 1) {
      const overflow = getComputedStyle(el).overflowX;
      if (overflow === "auto" || overflow === "scroll") return true;
    }
  }
  return false;
}
