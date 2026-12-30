// The next step's rows come in from the side the user went to: right for on, left for back.
import { type RefObject, useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "./reduced-motion";

export function useArrivesFrom(tray: RefObject<HTMLDivElement | null>, step: number) {
  const was = useRef(step);
  useLayoutEffect(() => {
    const way = Math.sign(step - was.current);
    was.current = step;
    const node = tray.current;
    if (!way || !node || typeof node.animate !== "function" || prefersReducedMotion()) return;
    for (const row of node.querySelectorAll("[data-answer-row]"))
      row.animate([{ transform: `translateX(${way * 28}px)`, opacity: 0.35 }, {}], {
        duration: 260,
        easing: "cubic-bezier(0.32, 0.72, 0, 1)",
      });
  }, [tray, step]);
}
