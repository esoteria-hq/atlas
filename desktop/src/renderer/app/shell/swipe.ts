// Two fingers retrace where the user has been (old Atlas
// apps/desktop/src/renderer/lib/swipe-nav.ts).
// macOS sends a swipe as wheel deltas plus a momentum tail; fingers moving right give negative
// deltaX.

export interface SwipeEvent {
  deltaX: number;
  deltaY: number;
  timeStamp: number;
  defaultPrevented: boolean;
  target: EventTarget | null;
}

export const SWIPE_GAP_MS = 300;
export const SWIPE_THRESHOLD_PX = 140;
export const SWIPE_DOMINANCE = 2;

export function createSwipeTracker(moves: {
  back: () => void;
  forward: () => void;
}): (event: SwipeEvent) => void {
  let sideways = 0;
  let vertical = 0;
  let lastAt = Number.NEGATIVE_INFINITY;
  let fired = false;
  let yielded = false;
  let checkedTarget = false;

  return (event) => {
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
