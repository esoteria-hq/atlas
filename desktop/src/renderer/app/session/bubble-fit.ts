// A wrapped bubble as wide as its widest line, where CSS would leave it the whole room with a blank
// strip beside its shorter lines. Pretext measures the lines without laying out the page.
import { measureLineStats, type PreparedText } from "@chenglou/pretext";

/** Pretext's widths can sit a fraction off the browser's, either way: a pixel of slack keeps every
 * line where the browser broke it. */
const SPARE_PX = 1;

/** The bubble's content box as the browser drew it, and the height of one of its lines. */
export type DrawnBox = { widthPx: number; heightPx: number; lineHeightPx: number };

/** The content width for `prepared` in `drawn`: its widest line once the browser has wrapped it,
 * or null where the browser drew no more lines than the user typed, so the box is already as wide
 * as its words. Whether a line wrapped is the browser's to say: Pretext's widths sit a hair off
 * the browser's, and a bubble its words fit is exactly as wide as its longest line. A line height
 * that can't be read says nothing, so the browser keeps the box. */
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
