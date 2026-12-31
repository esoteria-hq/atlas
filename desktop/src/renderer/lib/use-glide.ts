// Things that go to their new places instead of blinking there: where each stood is noted just
// before the change, and once it is drawn each goes on from there. One that wasn't there fades in.
import { type RefObject, useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { sleep } from "./timers";

const PAPER = "cubic-bezier(0.2, 0.7, 0.2, 1)";
const GLIDE_MS = 320;

const inView = (box: DOMRect) => box.right > 0 && box.left < window.innerWidth;

/** `note()` just before a change; what matches `[named]` in `within` goes on from there. */
export function useGlide(within: RefObject<HTMLElement | null>, named: string): () => void {
  const was = useRef<Map<string, DOMRect> | null>(null);
  const all = () => [...(within.current?.querySelectorAll<HTMLElement>(`[${named}]`) ?? [])];
  useLayoutEffect(() => {
    const before = was.current;
    if (!before) return;
    was.current = null;
    if (prefersReducedMotion()) return;
    for (const one of all()) {
      if (typeof one.animate !== "function") return;
      const now = one.getBoundingClientRect();
      const then = before.get(one.getAttribute(named) ?? "");
      if (then && (inView(then) || inView(now))) {
        const x = then.left - now.left;
        const y = then.top - now.top;
        if (Math.abs(x) + Math.abs(y) > 1)
          one.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], {
            duration: GLIDE_MS,
            easing: PAPER,
          });
      } else if (!then && inView(now)) {
        one.animate(
          [
            { opacity: 0, transform: "scale(0.96)" },
            { opacity: 1, transform: "none" },
          ],
          {
            duration: 220,
            easing: PAPER,
          },
        );
      }
    }
  });
  return () => {
    was.current = new Map(
      all().map((one) => [one.getAttribute(named) ?? "", one.getBoundingClientRect()]),
    );
  };
}

/** Lifts `el` from where `from` stands to its own place, or sets it back down there. */
export function lift(el: HTMLElement, from: DOMRect, way: "up" | "down"): Promise<unknown> {
  if (prefersReducedMotion() || typeof el.animate !== "function" || !from.width)
    return Promise.resolve();
  const to = el.getBoundingClientRect();
  const there = {
    transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width}, ${from.height / to.height})`,
  };
  const here = { transform: "none" };
  el.style.transformOrigin = "0 0";
  const duration = way === "up" ? 280 : 200;
  const moving = el.animate(way === "up" ? [there, here] : [here, there], {
    duration,
    easing: PAPER,
    fill: "forwards",
  });
  if (way === "up") void moving.finished.then(() => moving.cancel()).catch(() => undefined);
  // A machine too busy to draw it doesn't keep the user waiting for it.
  return Promise.race([moving.finished.catch(() => undefined), sleep(duration + 40)]);
}
