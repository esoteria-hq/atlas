// The capsule at the foot of a display or beside the pointer during a voice press.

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
  pointer,
  height,
  width = CAPSULE_WIDTH,
  topMargin = CAPSULE_TOP_MARGIN,
}: {
  area: Area;
  pointer?: { x: number; y: number } | null;
  height: number;
  width?: number;
  topMargin?: number;
}): Area {
  const tall = Math.min(
    area.height - topMargin,
    Math.max(CAPSULE_LEAST_HEIGHT, Math.round(height)),
  );
  if (
    pointer &&
    pointer.x >= area.x &&
    pointer.x < area.x + area.width &&
    pointer.y >= area.y &&
    pointer.y < area.y + area.height
  ) {
    const right = area.x + area.width;
    const bottom = area.y + area.height;
    const panel = Math.min(width, area.width);
    // Leave the pointer in the transparent shadow below the bar, or above the sheet.
    const above = Math.min(bottom, pointer.y + 10) - tall;
    const below = pointer.y + 12;
    const top = area.y + topMargin;
    return {
      x: Math.round(Math.max(area.x, Math.min(right - panel, pointer.x + 40 - panel / 2))),
      y: Math.round(above >= top ? above : Math.min(bottom - tall, Math.max(top, below))),
      width: panel,
      height: tall,
    };
  }
  return {
    x: Math.round(area.x + (area.width - width) / 2),
    y: area.y + area.height - tall,
    width,
    height: tall,
  };
}

/** The 36px listening bar sits between 40px of glass above and 38px below (capsule.css).
 * Prefer the space below the pointer and flip above when the whole window no longer fits. */
export function listeningBounds(area: Area, point: { x: number; y: number }): Area {
  const width = Math.min(360, area.width);
  const height = Math.min(CAPSULE_LEAST_HEIGHT, area.height);
  const below = point.y + 18 - 40;
  const above = point.y - 18 - 36 - 40;
  const bottom = area.y + area.height - height;
  return {
    x: Math.min(area.x + area.width - width, Math.max(area.x, Math.round(point.x - width / 2))),
    y: Math.min(bottom, Math.max(area.y, below <= bottom ? below : above)),
    width,
    height,
  };
}
