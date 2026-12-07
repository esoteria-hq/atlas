// Whether an element is within one screen of view.
import { useEffect, useState } from "react";

/** Whether `ref`'s element is within one screen of view (always, with no observer to ask). */
export function useNearView(ref: { current: Element | null }): boolean {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(([entry]) => entry?.isIntersecting && setNear(true), {
      root: el.closest("main"),
      rootMargin: `${window.innerHeight}px 0px`,
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [ref]);
  return near;
}
