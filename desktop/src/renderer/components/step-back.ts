// What stands open over Home (a card, a stack's rows) is placed by the page and as tall as its
// words, so what it lies over is different in every window. Anything it would cut through steps
// back whole: half an hour, or the end of a word past a card's side, says nothing.
import { type RefObject, useEffect } from "react";
import { laidIn } from "../lib/laid-out";
import { type Cancel, nextFrame } from "../lib/timers";
import { $boxOpen } from "../store/atlas-box";
import { OPENED } from "./row-hand";

/** What may lie under it, each as a whole. */
const UNDER = [
  "[data-home-head]",
  "[data-day-rule]",
  "[data-home-words] > div > :not([data-home-head])",
  ".home-ask",
  ".home-group:not([data-fan])",
  ".home-rest",
].join(", ");
/** A card keeps this much room round it for its shade. */
const CARD_ROOM = 32;
/** Nearer than this is as good as touching. */
const NEAR_PX = 4;

interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const meet = (a: Box, b: Box) =>
  a.left < b.right + NEAR_PX &&
  b.left < a.right + NEAR_PX &&
  a.top < b.bottom + NEAR_PX &&
  b.top < a.bottom + NEAR_PX;

/** Where what is open will stand once it has come up, not where it is on the way. */
function openBox(page: HTMLElement): Box | null {
  const at = page.getBoundingClientRect();
  const card = page.querySelector<HTMLElement>(OPENED);
  if (card) {
    const { left, top } = laidIn(page, card);
    return {
      left: at.left + left + CARD_ROOM,
      top: at.top + top + CARD_ROOM,
      right: at.left + left + card.offsetWidth - CARD_ROOM,
      bottom: at.top + top + card.offsetHeight - CARD_ROOM,
    };
  }
  const fan = page.querySelector<HTMLElement>("[data-fan]");
  const list = fan?.querySelector<HTMLElement>(":scope > .home-leaves")?.getBoundingClientRect();
  const head = fan?.querySelector(":scope > .home-stack-name")?.getBoundingClientRect();
  if (!list || !head) return null;
  return { left: head.left, top: head.top, right: head.right, bottom: list.bottom };
}

/** The part of it that is seen: the figures of the hour, not the room their line keeps. */
function seenOf(one: Element): Box {
  const face = one.matches("[data-home-head]") ? one.querySelector("[data-clock]") : null;
  if (face) {
    const box = face.getBoundingClientRect();
    return { left: box.left, right: box.right, top: box.top, bottom: box.bottom - box.height / 7 };
  }
  const leaf = one.querySelector('[data-behind="0"] .home-leaf, .home-leaf');
  return (leaf ?? one).getBoundingClientRect();
}

/** Marks (`data-under`) what stands open over the row in `lane` would cut through. */
export function useStepBack(lane: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    const row = lane.current;
    const page = row?.closest<HTMLElement>("[data-home]");
    if (!row || !page) return;
    let frame: Cancel | null = null;
    let watched: Element | null = null;
    const look = () => {
      frame = null;
      const open = page.querySelector(`${OPENED}, [data-fan] > .home-leaves`);
      if (open !== watched) {
        if (watched) sized.unobserve(watched);
        if (open) sized.observe(open);
        watched = open;
      }
      const box = open && openBox(page);
      for (const one of page.querySelectorAll(UNDER)) {
        const holds = open !== null && one.contains(open);
        // The box to ask in, once it is open, is what the user is at.
        const asks = $boxOpen.get() && one.matches(".home-ask");
        one.toggleAttribute("data-under", !!box && !holds && !asks && meet(box, seenOf(one)));
      }
    };
    const soon = () => {
      if (!frame) frame = nextFrame(look);
    };
    const sized = new ResizeObserver(soon);
    sized.observe(page);
    const changed = new MutationObserver(soon);
    changed.observe(row, { childList: true, subtree: true, attributeFilter: ["data-fan"] });
    const stopBox = $boxOpen.listen(soon);
    return () => {
      frame?.();
      stopBox();
      sized.disconnect();
      changed.disconnect();
    };
  }, [lane]);
}
