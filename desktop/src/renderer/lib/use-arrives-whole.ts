// A card that comes to the end of a log the user is at the end of is shown whole: the log goes on
// to its new end, as it does for a message. One who has scrolled away stays where they are.
import { type RefObject, useLayoutEffect } from "react";
import { scrollerOf } from "./scroll-into-view";

/** As near the end as this is at the end. */
const NEAR_PX = 60;

export function useArrivesWhole(card: RefObject<HTMLElement | null>, arrives: boolean): void {
  useLayoutEffect(() => {
    const node = card.current;
    const log = node && arrives ? scrollerOf(node) : null;
    if (!node || !log) return;
    const past = log.scrollHeight - log.clientHeight - log.scrollTop;
    if (past <= node.offsetHeight + NEAR_PX) log.scrollTop = log.scrollHeight;
  }, [card, arrives]);
}
