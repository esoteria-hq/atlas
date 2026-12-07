// A wrapped bubble as wide as its widest line; CSS alone leaves it the whole room.
import { measureLineStats, type PreparedText } from "@chenglou/pretext";

/** Pretext's widths sit a fraction off the browser's: a pixel of slack keeps every break. */
const SPARE_PX = 1;

export type DrawnBox = { widthPx: number; heightPx: number; lineHeightPx: number };

/** Its widest line once wrapped; null when the browser wrapped none, or no line height reads. */
export function fittedWidth(prepared: PreparedText, drawn: DrawnBox): number | null {
  if (!(drawn.lineHeightPx > 0)) return null;
  const drawnLines = Math.round(drawn.heightPx / drawn.lineHeightPx);
  const typedLines = measureLineStats(prepared, Number.POSITIVE_INFINITY).lineCount;
  if (drawnLines <= typedLines) return null;
  let lines = measureLineStats(prepared, drawn.widthPx);
  // The browser broke a line Pretext reads as fitting: Pretext finds that break a pixel narrower.
  if (lines.lineCount < drawnLines) lines = measureLineStats(prepared, drawn.widthPx - SPARE_PX);
  return Math.min(drawn.widthPx, Math.ceil(lines.maxLineWidth) + SPARE_PX);
}
