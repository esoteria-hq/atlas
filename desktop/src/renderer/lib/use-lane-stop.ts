// Which named group of a sideways page's lane (components/walk.tsx) the user has walked to, for the
// menu over it; and the way there from its name.
import { type RefObject, useEffect, useEffectEvent, useState } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { type Cancel, nextFrame } from "./timers";

export const gutterOf = (lane: HTMLElement): number =>
  Number.parseFloat(getComputedStyle(lane).scrollPaddingLeft) || 0;

const stopsOf = (lane: HTMLElement) => [...lane.querySelectorAll<HTMLElement>("[data-walk-stop]")];

export function slideLane(lane: HTMLElement, left: number, now = false): void {
  lane.scrollTo?.({ left, behavior: now || prefersReducedMotion() ? "instant" : "smooth" });
}

/** The lane on the page, one at a time. */
export const laneNow = (): HTMLElement | null => document.querySelector("main [data-walk-lane]");

/** Takes the lane to the group called `name`. `asked`: it was picked by name, so it stays named
 * until the user walks on by hand, though the group may not reach the left edge. */
export function walkToStop(name: string, { now = false, asked = false } = {}): void {
  const lane = laneNow();
  const stop = lane && stopsOf(lane).find((one) => one.dataset.walkStop === name);
  if (!lane || !stop) return;
  if (asked) lane.dataset.asked = "";
  else delete lane.dataset.asked;
  const x = stop.getBoundingClientRect().left - lane.getBoundingClientRect().left;
  slideLane(lane, lane.scrollLeft + x - gutterOf(lane), now);
}

/** The group the user is at: read a little further along the window the further along the lane they
 * are, so the last groups, which never reach its left edge, have their turn too. */
function stopAt(lane: HTMLElement): string | null {
  const most = lane.scrollWidth - lane.clientWidth;
  const along = most > 1 ? lane.scrollLeft / most : 0;
  const gutter = gutterOf(lane);
  const from = lane.getBoundingClientRect().left;
  const eye = from + gutter + along * (lane.clientWidth - 2 * gutter);
  let at: string | null = null;
  for (const stop of stopsOf(lane)) {
    if (at !== null && stop.getBoundingClientRect().left > eye + 1) break;
    at = stop.dataset.walkStop ?? null;
  }
  return at;
}

const BY_HAND = ["wheel", "pointerdown", "keydown"] as const;

/** Says each group the user walks to on the lane `inside` stands on; it opens at `openAt`. */
export function useLaneStop(
  inside: RefObject<HTMLElement | null>,
  onStop: (name: string) => void,
  openAt: string | null,
): void {
  const say = useEffectEvent(onStop);
  const [first] = useState(openAt);
  useEffect(() => {
    const lane = inside.current?.closest<HTMLElement>("[data-walk-lane]");
    const walk = lane?.closest("[data-walk]");
    if (!lane || !walk) return;
    if (first) walkToStop(first, { now: true, asked: true });
    let frame: Cancel | null = null;
    const look = () => {
      frame = null;
      const at = lane.dataset.asked === undefined ? stopAt(lane) : null;
      if (at) say(at);
    };
    const soon = () => {
      if (!frame) frame = nextFrame(look);
    };
    const byHand = () => {
      delete lane.dataset.asked;
    };
    lane.addEventListener("scroll", soon, { passive: true });
    for (const way of BY_HAND) walk.addEventListener(way, byHand, { passive: true });
    return () => {
      lane.removeEventListener("scroll", soon);
      for (const way of BY_HAND) walk.removeEventListener(way, byHand);
      frame?.();
    };
  }, [inside, first]);
}
