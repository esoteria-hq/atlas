// The light under what is chosen: one surface that glides from the last choice to the next, so a
// tray, a tab row or the rail reads as one lit thing moving, never two that blink.
import { useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { cn } from "../lib/utils";

const lastAt = new Map<string, { box: DOMRect; at: number }>();
/** A choice made again after this long is somewhere else on screen: the light starts there. */
const STALE_MS = 60_000;
/** Farther than this and it is another list, scrolled or redrawn, not the next choice. */
const FARTHEST = 900;

export function Lamp({ group, className }: { group: string; className?: string | undefined }) {
  const ref = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const lamp = ref.current;
    if (!lamp) return;
    const box = lamp.getBoundingClientRect();
    const last = lastAt.get(group);
    lastAt.set(group, { box, at: performance.now() });
    if (!last || !box.width || !last.box.width || typeof lamp.animate !== "function") return;
    const dx = last.box.left - box.left;
    const dy = last.box.top - box.top;
    if (performance.now() - last.at > STALE_MS || Math.hypot(dx, dy) > FARTHEST) return;
    if ((!dx && !dy) || prefersReducedMotion()) return;
    lamp.animate(
      [
        {
          transform: `translate(${dx}px, ${dy}px) scale(${last.box.width / box.width}, ${last.box.height / box.height})`,
        },
        { transform: "none" },
      ],
      { duration: 280, easing: "cubic-bezier(0.32, 0.72, 0, 1)" },
    );
    return () => {
      const now = lamp.getBoundingClientRect();
      if (now.width) lastAt.set(group, { box: now, at: performance.now() });
    };
  }, [group]);
  return (
    <span
      ref={ref}
      aria-hidden="true"
      data-lamp=""
      className={cn("lamp pointer-events-none absolute inset-0 origin-top-left", className)}
    />
  );
}
