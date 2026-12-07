// Where the window's page pane (`main`) stands as a page is first drawn in it.
import { type RefObject, useLayoutEffect } from "react";
import { bringIntoView } from "./scroll-into-view";
import { after, type Cancel, nextFrame } from "./timers";

const GROW_MS = 2000;
const OWN_MOVES = ["wheel", "keydown", "pointerdown", "touchmove"] as const;

let start: { visit: number; top: number } | null = null;
let given: HTMLElement | null = null;

/** Names where the pane starts for `visit`, the page now arriving; null leaves it as it stands. */
export function startAt(visit: number, top: number | null): void {
  start = top === null ? null : { visit, top };
  given = null;
}

/** The place a come-back gives back with no scroll of its own: kept whole when the page, still
 * drawing, takes its start again. */
export function keepWhole(element: HTMLElement): void {
  given = element;
}

// Scroll anchoring is off while held, or a page settling shorter above the rows in view carries the
// scroll up.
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

// The browser's cut leaves the pane at its end; a pane short of `top` elsewhere was moved by the
// page.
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
