// Where the capsule's window stands on a display (main/capsule.ts's place, and the capsule lab):
// bottom centre of the work area, its foot on the area's foot, as tall as its renderer reports,
// never nearer the top than TOP_MARGIN. Pure, so the lab places its frame by the same sums.

/** The window's width: the widest sheet (480) with room for its shadow and light on each side (P7,
 * P32). Its empty glass passes clicks through (P-R206), so the room costs the app behind nothing. */
export const CAPSULE_WIDTH = 600;

/** The sheet's room on a display (P7, P15): 420px wide where the work area is under 1440 wide,
 * else 480; never taller than 560px or 60% of the work area. */
export function sheetRoom(area: { width: number; height: number }): {
  sheetWidest: 420 | 480;
  sheetTallest: number;
} {
  return {
    sheetWidest: area.width < 1440 ? 420 : 480,
    sheetTallest: Math.round(Math.min(560, area.height * 0.6)),
  };
}
/** The capsule alone with the room for its light above (40) and its shadow below (38) (P32); the
 * renderer's reports never go below it. */
export const CAPSULE_LEAST_HEIGHT = 36 + 40 + 38;
/** How near an answer's window may come to the top of the screen (old Atlas ANSWER_TOP_MARGIN). */
export const CAPSULE_TOP_MARGIN = 24;

export interface Area {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The window's bounds in `area` for content `height` tall. */
export function capsuleBounds({
  area,
  height,
  width = CAPSULE_WIDTH,
  topMargin = CAPSULE_TOP_MARGIN,
}: {
  area: Area;
  height: number;
  width?: number;
  topMargin?: number;
}): Area {
  const tall = Math.min(
    area.height - topMargin,
    Math.max(CAPSULE_LEAST_HEIGHT, Math.round(height)),
  );
  return {
    x: Math.round(area.x + (area.width - width) / 2),
    y: area.y + area.height - tall,
    width,
    height: tall,
  };
}
