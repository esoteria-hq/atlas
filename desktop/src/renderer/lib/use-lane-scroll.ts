// Follows a sideways scroller whose ground the page lays out itself (the Calendar's days): what
// is in view as it moves, the keys, and going where the user asked. The same place stays put when
// the ground under it changes.
import { type RefObject, useEffectEvent, useLayoutEffect, useRef } from "react";
import { type Stride, strideOf } from "./lane-stride";

export function useLaneScroll(
  lane: RefObject<HTMLDivElement | null>,
  does: {
    /** What is in view changed: a scroll, or the lane's own size. */
    onScroll: (node: HTMLDivElement) => void;
    /** A key pressed anywhere in the window. */
    onKey: (event: KeyboardEvent) => void;
    onGone: () => void;
    /** Changes when the ground does; `held` is then where the place in view has gone. */
    ground: string;
    held: () => number | null;
    /** Changes each time the user asks to go somewhere; `arrival` is where that stands. */
    went: string;
    arrival: (node: HTMLDivElement) => number | null;
    /** What the arrival depends on has been read: until then it may be gone to again. */
    ready: boolean;
  },
): { stride: RefObject<Stride | null>; go: (x: number, now?: boolean) => void } {
  const stride = useRef<Stride | null>(null);
  const byHand = useRef(false);
  const arrived = useRef(false);
  const wasReady = useRef(does.ready);
  const scrolled = useEffectEvent(() => {
    const node = lane.current;
    if (node && node.clientWidth > 0) does.onScroll(node);
  });
  const gone = useEffectEvent(() => does.onGone());
  const key = useEffectEvent((event: KeyboardEvent) => does.onKey(event));
  // Before the arrival below, which it carries.
  useLayoutEffect(() => {
    const node = lane.current;
    if (!node) return;
    const moved = strideOf(node, () => {
      byHand.current = true;
    });
    stride.current = moved;
    const scroll = () => scrolled();
    const press = (event: KeyboardEvent) => key(event);
    node.addEventListener("scroll", scroll, { passive: true });
    window.addEventListener("keydown", press);
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(scroll);
    sized?.observe(node);
    return () => {
      moved.stop();
      stride.current = null;
      node.removeEventListener("scroll", scroll);
      window.removeEventListener("keydown", press);
      sized?.disconnect();
      gone();
    };
  }, [lane]);

  const hold = useEffectEvent(() => {
    const x = does.held();
    if (x !== null) stride.current?.shift(x);
  });
  useLayoutEffect(() => hold(), [does.ground]);

  const go = (x: number, now = false) => stride.current?.go(x, now);
  const arrive = useEffectEvent((now: boolean) => {
    const node = lane.current;
    const x = node && does.arrival(node);
    byHand.current = false;
    if (x !== null) go(x, now);
  });
  useLayoutEffect(() => {
    arrive(!arrived.current);
    arrived.current = true;
  }, [does.went]);
  useLayoutEffect(() => {
    if (does.ready && !wasReady.current && !byHand.current) arrive(true);
    wasReady.current = does.ready;
  }, [does.ready]);
  return { stride, go };
}
