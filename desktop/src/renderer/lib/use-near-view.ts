// Whether an element is within one screen of view (Make's near-view rule): a list tile reads its
// sheet's cells only once it is near, and keeps them.
import { useEffect, useState } from "react";

/** Whether `ref`'s element is within one screen of view (always, with no observer to ask). */
export function useNearView(ref: { current: Element | null }): boolean {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(([entry]) => entry?.isIntersecting && setNear(true), {
      // The page scrolls inside the shell's main, not the window (A-NEAR).
      root: el.closest("main"),
      // One screen above and below.
      rootMargin: `${window.innerHeight}px 0px`,
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [ref]);
  return near;
}
