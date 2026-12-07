// Keeps an opened card from being left cut by the pane's edge.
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

export const CLEAR_PX = 12;

/**
 * Where the pane's scroll must stand for `element` to sit whole inside it; null when it already
 * does.
 */
export function scrollTarget(element: HTMLElement): number | null {
  return sharedTarget(element, cardFoot(element));
}

const RESIZED_MS = 150;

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
