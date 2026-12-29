// Where the capsule's window stands on a display: bottom centre of the work area, its foot on its
// foot.

import type { CapsuleView } from "../preload/bridge";

/** Main sizes and parks the same sheets the renderer draws above the bar. */
export function hasSheet(view: CapsuleView): boolean {
  return (
    view.kind === "meeting-offer" ||
    view.kind === "answer" ||
    view.kind === "questions" ||
    view.kind === "point-ask" ||
    (view.kind === "listening" && Boolean(view.under)) ||
    (view.kind === "writing" &&
      (view.stage === "review" || view.stage === "held" || view.stage === "uncertain"))
  );
}

/** The widest sheet (480) with room for its shadow and light each side; its empty glass passes
 * clicks through, so the room costs the app behind nothing. */
export const CAPSULE_WIDTH = 600;

export function sheetRoom(area: { width: number; height: number }): {
  sheetWidest: 420 | 480;
  sheetTallest: number;
} {
  return {
    sheetWidest: area.width < 1440 ? 420 : 480,
    sheetTallest: Math.round(Math.min(560, area.height * 0.6)),
  };
}
/** The capsule alone with the room for its light above and its shadow below; the renderer's
 * reports never go below it. */
export const CAPSULE_LEAST_HEIGHT = 36 + 40 + 38;
export const CAPSULE_TOP_MARGIN = 24;

export interface Area {
  x: number;
  y: number;
  width: number;
  height: number;
}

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
