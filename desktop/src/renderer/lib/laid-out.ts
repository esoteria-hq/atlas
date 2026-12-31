// Where a thing was laid, not where it is drawn: cards on a lane are drawn in piles at its two ends
// (components/pile.css), and what goes by their order or their row must not see that.

/** How far right and down `one` was laid from `within`. */
export function laidIn(within: Element, one: HTMLElement): { left: number; top: number } {
  let [left, top] = [0, 0];
  for (
    let at: Element | null = one;
    at instanceof HTMLElement && at !== within;
    at = at.offsetParent
  ) {
    left += at.offsetLeft;
    top += at.offsetTop;
  }
  return { left, top };
}

/** Its place among its neighbours: laid out on a lane that piles, else as it is on the screen. */
export function placeOf(one: HTMLElement): { left: number; top: number } {
  const lane = one.offsetParent && one.closest("[data-walk-lane]:not([data-flat])");
  return lane ? laidIn(lane, one) : one.getBoundingClientRect();
}
