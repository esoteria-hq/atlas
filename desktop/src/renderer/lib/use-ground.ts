// A wide piece of ground seen through a frame: it is pulled along by the hand and runs on when
// thrown, a wheel that can't take the page down takes it sideways, and it glides to a place asked
// for. Where it stands is the user's once they have moved it.
import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { after, type Cancel, nextFrame } from "./timers";

/** A press that moves less than this is a press, not a pull. */
export const PULL_PX = 4;
const THROW_MS = 300;
/** What stands on the ground and answers for itself: a press there never pulls. */
const STANDS = "[data-stands], [data-carry]";

export function useGround(
  lane: RefObject<HTMLDivElement | null>,
  {
    start,
    width,
    onView,
    outer = false,
  }: {
    /** How far along it opens. */
    start: number;
    /** How wide the ground is. */
    width: number;
    /** The frame's width, as it is measured. */
    onView: (view: number) => void;
    /** It stands on a page's own lane (`Walk`), which is what moves. */
    outer?: boolean;
  },
) {
  const moves = (): HTMLElement | null =>
    outer ? (lane.current?.closest<HTMLElement>("[data-walk-lane]") ?? null) : lane.current;
  const mover = useRef(moves);
  useLayoutEffect(() => {
    mover.current = moves;
  });
  const pulled = useRef(false);
  const glide = useRef<(x: number) => void>(() => undefined);
  useLayoutEffect(() => {
    const node = mover.current();
    if (!node) return;
    const measure = () => {
      if (node.clientWidth) onView(node.clientWidth);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const sized = new ResizeObserver(measure);
    sized.observe(node);
    return () => sized.disconnect();
  }, [onView, outer]);
  const stood = useRef<{ at: number; left: number } | null>(null);
  useLayoutEffect(() => {
    const node = mover.current();
    if (!node) return;
    // A resize, or a thing come or gone, moves the place it opened at: the ground moves with it.
    const was = stood.current;
    const unmoved = !was || Math.abs(node.scrollLeft - was.left) < 1;
    standAt(node, unmoved ? start : node.scrollLeft + start - was.at);
    stood.current = { at: start, left: node.scrollLeft };
  }, [start, width, outer]);

  useEffect(() => {
    const node = mover.current();
    if (!node) return;
    let frame: Cancel | null = null;
    const still = () => {
      frame?.();
      frame = null;
    };
    glide.current = (x) => {
      still();
      const to = Math.max(0, Math.min(node.scrollWidth - node.clientWidth, x));
      if (prefersReducedMotion()) {
        node.scrollLeft = to;
        return;
      }
      const step = () => {
        const left = to - node.scrollLeft;
        if (Math.abs(left) < 1) {
          node.scrollLeft = to;
          return;
        }
        node.scrollLeft += Math.abs(left) < 6 ? Math.sign(left) : left * 0.18;
        frame = nextFrame(step);
      };
      frame = nextFrame(step);
    };
    if (outer) return still;
    const wheel = (event: WheelEvent) => {
      still();
      if (event.ctrlKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      if (event.target instanceof Element && goesDown(event.target, node.closest("main"))) return;
      event.preventDefault();
      node.scrollLeft += event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
    };
    let hold: { x: number; left: number; pace: number; at: number } | null = null;
    const down = (event: PointerEvent) => {
      still();
      pulled.current = false;
      if (event.pointerType !== "mouse" || event.button !== 0) return;
      if (event.target instanceof Element && event.target.closest(STANDS)) return;
      hold = { x: event.clientX, left: node.scrollLeft, pace: 0, at: performance.now() };
    };
    const move = (event: PointerEvent) => {
      if (!hold || !(event.buttons & 1)) return;
      const by = event.clientX - hold.x;
      if (!pulled.current && Math.abs(by) < PULL_PX) return;
      if (!pulled.current) {
        pulled.current = true;
        node.setPointerCapture?.(event.pointerId);
        node.toggleAttribute("data-pulling", true);
      }
      const now = performance.now();
      const was = node.scrollLeft;
      node.scrollLeft = hold.left - by;
      hold.pace = hold.pace * 0.6 + ((node.scrollLeft - was) / Math.max(1, now - hold.at)) * 0.4;
      hold.at = now;
    };
    const up = () => {
      const was = hold;
      hold = null;
      node.removeAttribute("data-pulling");
      if (!was || !pulled.current) return;
      if (performance.now() - was.at < 60 && Math.abs(was.pace) > 0.15)
        glide.current(node.scrollLeft + was.pace * THROW_MS);
      // The press that ends a pull is still to come; it reads `pulled` and is dropped.
      after(0, () => {
        pulled.current = false;
      });
    };
    node.addEventListener("wheel", wheel, { passive: false });
    node.addEventListener("pointerdown", down);
    node.addEventListener("pointermove", move);
    node.addEventListener("pointerup", up);
    node.addEventListener("pointercancel", up);
    return () => {
      still();
      node.removeEventListener("wheel", wheel);
      node.removeEventListener("pointerdown", down);
      node.removeEventListener("pointermove", move);
      node.removeEventListener("pointerup", up);
      node.removeEventListener("pointercancel", up);
    };
  }, [outer]);

  return {
    /** How far along it stands now, and how wide the frame is. */
    seen: () => mover.current()?.scrollLeft ?? 0,
    glide: (x: number) => glide.current(x),
    /** Whether the press now ending was a pull. */
    pulled: () => pulled.current,
  };
}

function standAt(node: HTMLElement, left: number): void {
  node.scrollLeft = left;
}

/** Whether anything from `el` up to the page itself has more to show down or up. */
function goesDown(el: Element, page: Element | null): boolean {
  for (let at: Element | null = el; at; at = at.parentElement) {
    if (at.scrollHeight > at.clientHeight + 1) {
      const { overflowY } = getComputedStyle(at);
      if (overflowY === "auto" || overflowY === "scroll") return true;
    }
    if (at === page) return false;
  }
  return false;
}

/** Brings `x` into the frame once it has been asked for a moment, if it isn't in it already. */
export function useComesTo(
  lane: RefObject<HTMLDivElement | null>,
  x: number | undefined,
  glide: (x: number) => void,
): void {
  const go = useRef(glide);
  useEffect(() => {
    go.current = glide;
  });
  useEffect(() => {
    const node = lane.current?.closest<HTMLElement>("[data-walk-lane]") ?? lane.current;
    if (!node || x === undefined) return;
    if (x > node.scrollLeft + 24 && x < node.scrollLeft + node.clientWidth - 24) return;
    return after(220, () => go.current(x - node.clientWidth / 2));
  }, [lane, x]);
}
