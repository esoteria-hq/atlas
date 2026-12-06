// R96: an opened card (a Needs you row become its card, Home's Finding or result) is never left cut
// by the pane's edge. It is brought into view once its layout has settled: on the second frame, and
// again each time it changes size in its first 300 ms (its say line deciding whether it takes a
// line of its own, a text box growing), with 12 px clear under its keys. A card that already fits
// leaves the page where it is; one taller than the pane keeps its top in view.
import {
  bringIntoView,
  bringOpenedIntoView,
  cardFoot,
  SETTLE_MS,
  scrollTarget as sharedTarget,
} from "../../lib/scroll-into-view";
import { useEffect } from "react";
import { after, type Cancel } from "../../lib/timers";
import { LIT_CARD } from "../../components/lit-card";

export { bringOpenedIntoView, SETTLE_MS };

/** Clear room under an opened card's keys, from the pane's visible bottom. */
export const CLEAR_PX = 12;

/** Where the pane's scroll must stand for `element` to sit whole inside it, clear of a pinned
 * label, with 20 px under its light where the window allows and else `CLEAR_PX` under its keys;
 * null when it already does (`lib/scroll-into-view.ts`, R121). */
export function scrollTarget(element: HTMLElement): number | null {
  return sharedTarget(element, cardFoot(element));
}

/** How long after a resize's last event the opened card is looked at again. */
const RESIZED_MS = 150;

/** On a resize, once it settles (150 ms after its last event), an opened card whose main key left
 * the view is brought back by the same least move, at once. Nothing opens or shuts (R73, R121 e). */
export function useKeepOpenedInView(): void {
  useEffect(() => {
    let stop: Cancel = () => undefined;
    const settled = () => {
      const key = document.querySelector<HTMLElement>(
        `main [data-need] [data-main-key], main :is(${LIT_CARD}) [data-main-key]`,
      );
      const card = key?.closest<HTMLElement>(`${LIT_CARD}, [data-need]`);
      const pane = card?.closest("main");
      if (!key || !card || !pane) return;
      const box = key.getBoundingClientRect();
      const view = pane.getBoundingClientRect();
      if (box.top >= view.top && box.bottom <= Math.min(view.bottom, window.innerHeight)) return;
      bringIntoView(card, { foot: cardFoot(card) });
    };
    const onResize = () => {
      stop();
      stop = after(RESIZED_MS, settled);
    };
    window.addEventListener("resize", onResize);
    return () => {
      stop();
      window.removeEventListener("resize", onResize);
    };
  }, []);
}
