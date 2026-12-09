// Tracks whether a scrollable pane has been scrolled away from its end, and jumps back cleanly.
import { type RefObject, useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { scrollerOf } from "./scroll-into-view";

const AT_END_RATIO = 0.2;
const MIN_OVERFLOW_PX = 24;

function activeScroller(log: HTMLElement): HTMLElement {
  if (log.clientHeight > 0 && log.scrollHeight > log.clientHeight) return log;
  const inner = log.firstElementChild;
  return (inner instanceof HTMLElement ? scrollerOf(inner) : null) ?? log;
}

function atEnd(pane: HTMLElement): boolean {
  return pane.scrollHeight - pane.scrollTop - pane.clientHeight <= AT_END_RATIO * pane.clientHeight;
}

function isAwayFromEnd(log: HTMLElement): boolean {
  const pane = activeScroller(log);
  return (
    pane.clientHeight > 0 && pane.scrollHeight > pane.clientHeight + MIN_OVERFLOW_PX && !atEnd(pane)
  );
}

/** Reports when `log` (or its scrolling ancestor) is scrolled up away from the end. */
export function useScrollAway(
  log: RefObject<HTMLElement | null>,
  {
    scope,
    active,
    jumpOverride,
  }: {
    scope: string;
    active: boolean;
    jumpOverride?: () => boolean;
  },
) {
  const [state, setState] = useState({ scope, away: false });
  const jumping = useRef(false);
  const lastTop = useRef(0);

  useEffect(() => {
    jumping.current = false;
  }, [scope]);

  useEffect(() => {
    const element = log.current;
    if (!element || !active) return;
    const sync = () => {
      const pane = activeScroller(element);
      if (jumping.current) {
        if (atEnd(pane)) {
          jumping.current = false;
        } else if (pane.scrollTop < lastTop.current) {
          jumping.current = false;
        } else {
          lastTop.current = pane.scrollTop;
          return;
        }
      }
      const next = isAwayFromEnd(element);
      setState((prev) =>
        prev.scope === scope && prev.away === next ? prev : { scope, away: next },
      );
    };
    const onScroll = (event: Event) => {
      if (event.target instanceof Node && event.target.contains(element)) sync();
    };
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    window.addEventListener("resize", sync);
    return () => {
      document.removeEventListener("scroll", onScroll, { capture: true });
      window.removeEventListener("resize", sync);
    };
  }, [log, active, scope]);

  const jumpToEnd = () => {
    const element = log.current;
    if (!element) return;
    const pane = activeScroller(element);
    jumping.current = true;
    lastTop.current = pane.scrollTop;
    setState({ scope, away: false });
    if (jumpOverride?.()) return;
    if (typeof pane.scrollTo === "function")
      pane.scrollTo({
        top: pane.scrollHeight,
        behavior: prefersReducedMotion() ? "auto" : "smooth",
      });
    else pane.scrollTop = pane.scrollHeight;
  };

  return {
    away: active && state.scope === scope && state.away,
    jumpToEnd,
  };
}
