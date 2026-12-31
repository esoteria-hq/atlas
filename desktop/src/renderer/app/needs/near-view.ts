// A long tray draws every tile, and what is slow on one (faces, money, its keys) only once it is
// within a screen or so of view.
const AHEAD = "0px 1200px";

/** A ref for a mark inside a thing on the lane: `near` runs once that thing is near view. */
export const nearView = (near: () => void) => (mark: HTMLElement | null) => {
  const thing = mark?.closest("[data-need-cell]");
  const lane = thing?.closest("[data-walk-lane]");
  if (!mark) return;
  if (!thing || !lane || typeof IntersectionObserver === "undefined") return near();
  const seen = new IntersectionObserver(
    (changes) => {
      if (!changes.some((one) => one.isIntersecting)) return;
      seen.disconnect();
      near();
    },
    { root: lane, rootMargin: AHEAD },
  );
  seen.observe(thing);
  return () => seen.disconnect();
};
