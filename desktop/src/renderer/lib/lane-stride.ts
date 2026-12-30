// Moves a sideways lane as Walk moves its own (components/walk.tsx): a wheel takes it
// sideways, a pull carries on as the hand let go, and `go` glides it to a place.
import { prefersReducedMotion } from "./reduced-motion";
import { type Cancel, nextFrame } from "./timers";

/** A wheel's click is this big or bigger; fingers move in smaller steps. */
const CLICK_PX = 40;
/** How long a glide takes to cover two thirds of what is left, however often frames come. */
const GLIDE_MS = 84;
/** The longest one frame counts for, so a late one never jumps. */
const FRAME_MS = 50;
/** Farther than this many views and it leaps, to land a few steps before the place. */
const LEAP_VIEWS = 2.5;
const LAND_PX = 520;

export interface Stride {
  /** Sends it to `x`: a glide, which leaps most of a long way, or there at once. */
  go: (x: number, now?: boolean) => void;
  /** The hand's own move, there at once. */
  pull: (x: number) => void;
  /** Lets go of a pull at `speed`, in pixels a millisecond. */
  toss: (speed: number) => void;
  /** The ground moved: what was in view is at `x` now, and where it is going moves too. */
  shift: (x: number) => void;
  /** Whether it is on its way somewhere it was sent, not moved by hand. */
  sent: () => boolean;
  stop: () => void;
}

export function strideOf(node: HTMLElement, onHand: () => void): Stride {
  let to: number | null = null;
  let sent = false;
  let frame: Cancel | null = null;
  /** Where it is, kept whole: the scroll rounds, and slow steps would be lost. */
  let x = 0;
  let last = 0;
  const most = () => Math.max(0, node.scrollWidth - node.clientWidth);
  const rest = () => {
    to = null;
    sent = false;
    frame?.();
    frame = null;
  };
  const step = () => {
    frame = null;
    if (to === null) return;
    const now = performance.now();
    x += (to - x) * (1 - Math.exp(-Math.min(FRAME_MS, now - last) / GLIDE_MS));
    last = now;
    if (Math.abs(to - x) < 0.6) {
      node.scrollLeft = to;
      rest();
      // The last step may round to where it already is, and then no scroll is heard.
      node.dispatchEvent(new Event("scroll"));
      return;
    }
    node.scrollLeft = x;
    frame = nextFrame(step);
  };
  const head = (there: number, asked: boolean) => {
    to = Math.max(0, Math.min(most(), Math.round(there)));
    sent = asked;
    if (prefersReducedMotion()) {
      node.scrollLeft = to;
      return rest();
    }
    if (frame) return;
    x = node.scrollLeft;
    last = performance.now();
    frame = nextFrame(step);
  };
  const wheel = (event: WheelEvent) => {
    if (event.ctrlKey || event.defaultPrevented) return;
    if (Math.abs(event.deltaX) >= Math.abs(event.deltaY)) {
      onHand();
      return rest();
    }
    if (goesDown(event.target, node.closest("main") ?? node, event.deltaY)) return;
    event.preventDefault();
    onHand();
    const by = event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
    if (Math.abs(by) >= CLICK_PX) return head((to ?? node.scrollLeft) + by * 1.4, false);
    rest();
    node.scrollLeft += by;
  };
  node.addEventListener("wheel", wheel, { passive: false });
  return {
    go: (place, now = false) => {
      if (node.clientWidth === 0) return;
      const there = Math.max(0, Math.min(most(), place));
      const by = there - node.scrollLeft;
      if (now) {
        rest();
        node.scrollLeft = there;
        return;
      }
      // The day it leaves is not the day it comes to: said before the leap is heard.
      head(there, true);
      if (Math.abs(by) > node.clientWidth * LEAP_VIEWS) {
        x = there - Math.sign(by) * LAND_PX;
        node.scrollLeft = x;
      }
    },
    pull: (place) => {
      onHand();
      rest();
      node.scrollLeft = place;
    },
    toss: (speed) => {
      if (Math.abs(speed) > 0.15) head(node.scrollLeft + speed * 260, false);
    },
    shift: (place) => {
      const by = place - node.scrollLeft;
      if (Math.abs(by) < 1) return;
      if (to !== null) to += by;
      x += by;
      node.scrollLeft = place;
    },
    sent: () => sent,
    stop: () => {
      rest();
      node.removeEventListener("wheel", wheel);
    },
  };
}

/** Whether `el` or something round it, up to `within`, can still go up or down by `by`. */
function goesDown(el: EventTarget | null, within: Element, by: number): boolean {
  for (let at = el instanceof Element ? el : null; at; at = at.parentElement) {
    if (at.scrollHeight > at.clientHeight + 1) {
      const { overflowY } = getComputedStyle(at);
      const room = by > 0 ? at.scrollHeight - at.clientHeight - at.scrollTop : at.scrollTop;
      if ((overflowY === "auto" || overflowY === "scroll") && room > 1) return true;
    }
    if (at === within) break;
  }
  return false;
}
