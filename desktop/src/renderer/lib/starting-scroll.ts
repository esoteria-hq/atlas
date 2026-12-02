// Where the window's page pane (`main`) stands as a page is first drawn in it (Akash's ruling 2,
// FABLE-CRITERIA item 3: R1, R2, R5, R6). keep-place names the start for the visit now arriving
// (`startAt`): 0 for a page opened, the scroll it was left at for a come-back.
// `useStartingScroll` puts the pane there once the page's elements are in, before the paint and
// before the page's own effects, so a page that sets its own scroll as it arrives does so after
// and keeps it (R3). Until that first paint a come-back's start can't be cut short or carried off
// by the browser's scroll anchoring: a page that settles shorter above the rows in view (Needs
// you) would otherwise end a few rows above where it was left. A page still drawing at its first
// paint (a waiting frame) that cuts the start short, the pane left at its end, takes it once more
// when its height first changes, the place given back then kept whole; dropped once anything else
// moves the pane (the person, or the page itself), or after two seconds. A pane short of the start
// but not at its end was moved by the page itself (R3) and is left alone.
import { type RefObject, useLayoutEffect } from "react";
import { bringIntoView } from "./scroll-into-view";
import { after, type Cancel, nextFrame } from "./timers";

/** How long a page still drawing is watched for its height to change. */
const GROW_MS = 2000;
/** What a person does that moves the pane themselves. */
const OWN_MOVES = ["wheel", "keydown", "pointerdown", "touchmove"] as const;

let start: { visit: number; top: number } | null = null;
let given: HTMLElement | null = null;

/** Names where the pane starts for `visit`, the page now arriving; null leaves it as it stands. */
export function startAt(visit: number, top: number | null): void {
  start = top === null ? null : { visit, top };
  given = null;
}

/** The place a come-back gives back with no scroll of its own (a meeting on the Calendar): kept
 * whole when the page, still drawing, takes its start again (R6). */
export function keepWhole(element: HTMLElement): void {
  given = element;
}

/** Holds `pane` at `top` while the page lays itself out: an unseen 1 px mark keeps its scroll range
 * down to `top`, so no layout can cut the scroll above it, and the browser's scroll anchoring is
 * off, so a page settling shorter above the rows in view (Needs you) doesn't carry the scroll up
 * with them. The returned call takes both back. */
function holdFloor(pane: HTMLElement, top: number): Cancel {
  if (top <= 0) return () => undefined;
  const floor = document.createElement("div");
  floor.setAttribute("aria-hidden", "true");
  floor.style.cssText = `position: absolute; top: ${top + pane.clientHeight - 1}px; left: 0; width: 1px; height: 1px; visibility: hidden; pointer-events: none`;
  pane.append(floor);
  const anchor = pane.style.getPropertyValue("overflow-anchor");
  pane.style.setProperty("overflow-anchor", "none");
  return () => {
    floor.remove();
    pane.style.setProperty("overflow-anchor", anchor);
  };
}

/** Puts `pane` at `top`, held there until the page's first paint, then cut to the page's height
 * and watched when the page cut it short. */
function startScroll(pane: HTMLElement, top: number): Cancel {
  const dropFloor = holdFloor(pane, top);
  pane.scrollTop = top;
  let stopWatch: Cancel = () => undefined;
  const stopFrame = nextFrame(() => {
    dropFloor();
    stopWatch = watchShort(pane, top);
  });
  return () => {
    stopFrame();
    dropFloor();
    stopWatch();
  };
}

/** Watches a page that cut the start short, putting `pane` back at `top` when its height first
 * changes. The browser's cut leaves the pane at its end; a pane short of `top` anywhere else was
 * moved by the page itself as it arrived (R3), and is left there. */
function watchShort(pane: HTMLElement, top: number): Cancel {
  const at = pane.scrollTop;
  if (at + 1 >= top || at + pane.clientHeight + 1 < pane.scrollHeight) return () => undefined;
  const height = pane.scrollHeight;
  let stopTimer: Cancel = () => undefined;
  const stop = () => {
    watch.disconnect();
    stopTimer();
    for (const kind of OWN_MOVES) window.removeEventListener(kind, stop, true);
  };
  const watch = new MutationObserver(() => {
    if (pane.scrollTop !== at) return stop();
    if (pane.scrollHeight === height) return;
    stop();
    pane.scrollTop = top;
    if (given?.isConnected) bringIntoView(given);
  });
  watch.observe(pane, { childList: true, subtree: true, attributes: true, characterData: true });
  for (const kind of OWN_MOVES) window.addEventListener(kind, stop, true);
  stopTimer = after(GROW_MS, stop);
  return stop;
}

/** Puts `pane` at the start named for `visit` as the page is first drawn. Called by a component
 * drawn in the pane ahead of the page, so its layout effect runs before the page's own. */
export function useStartingScroll(pane: RefObject<HTMLElement | null>, visit: number): void {
  useLayoutEffect(() => {
    const element = pane.current;
    if (!element || start?.visit !== visit) return;
    return startScroll(element, start.top);
  }, [pane, visit]);
}
