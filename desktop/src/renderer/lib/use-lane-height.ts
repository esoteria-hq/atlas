// How tall the lane an element stands on is (components/walk.tsx), for what stands on it in rows.
import { useLayoutEffect, useState } from "react";

/** The ref for the element, and its lane's height; null until measured, or where nothing can be. */
export function useLaneHeight(): [ref: (el: HTMLElement | null) => void, height: number | null] {
  const [el, setEl] = useState<HTMLElement | null>(null);
  const [height, setHeight] = useState<number | null>(null);
  useLayoutEffect(() => {
    const walk = el?.closest("[data-walk]");
    if (!walk || typeof ResizeObserver === "undefined") return;
    const fit = () => setHeight(walk.clientHeight);
    fit();
    const sized = new ResizeObserver(fit);
    sized.observe(walk);
    return () => sized.disconnect();
  }, [el]);
  return [setEl, height];
}
