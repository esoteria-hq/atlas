// Which short stretches stand under what needs the user, in the lane's first column. The area's own
// board comes right after that column, so one with no room under it goes behind the board instead.

export const SIDES = ["underWay", "today", "noticed"] as const;
type Side = (typeof SIDES)[number];

/** The lane where nothing can be measured: a window of 900. */
export const LANE_UNKNOWN = 680;
/** A big window's: a third stretch fits under two. */
export const ROOMY_LANE = 960;
/** What the lane keeps for its rule and its own padding. */
const LANE_KEEPS_PX = 62;
const NAME_PX = 42;
const GAP_PX = 24;
const ROWS_PX: Record<"needs" | "underWay" | "today", number> = {
  needs: 50,
  underWay: 58,
  today: 58,
};
/** The card a routine is suggested on, as short as it goes with its words whole. */
const NOTICED_PX = 316;

const tallOf = (what: "needs" | Side, count: number): number =>
  count === 0
    ? 0
    : NAME_PX + GAP_PX + (what === "noticed" ? NOTICED_PX : 14 + count * ROWS_PX[what]);

/** Those that fit under what needs the user, in order; the first that doesn't ends the column. */
export function fitsBeside(
  lane: number,
  counts: Readonly<Record<"needs" | Side, number>>,
): readonly Side[] {
  let left = lane - LANE_KEEPS_PX + GAP_PX - tallOf("needs", counts.needs);
  const fits: Side[] = [];
  for (const side of SIDES) {
    left -= tallOf(side, counts[side]);
    if (left < 0) break;
    fits.push(side);
  }
  return fits;
}
