// Whether an element is near enough to be read: along the lane it stands on, which cuts off what is
// past its edge, or down its page where there is no lane.
import { type RefObject, useEffect, useState } from "react";

const NEAR = "600px";

/** Whether `ref`'s element is near view, for good once it was (always, with no observer to ask). */
export function useNearLane(ref: RefObject<Element | null>): boolean {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (!el || near) return;
    const seen = new IntersectionObserver(([entry]) => entry?.isIntersecting && setNear(true), {
      root: el.closest("[data-walk-lane]") ?? el.closest("main"),
      rootMargin: NEAR,
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [ref, near]);
  return near;
}
