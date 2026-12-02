// A box as wide as the line in it (old Atlas shared/pill-sheet.ts sheetWidthPx, ADR-368): the sheet
// sized to its answer, and the capsule's line to its words (FIX-SPEC-PILL P3). CSS alone sizes
// each right; the measured width is what lets it grow and shrink smoothly, since an intrinsic
// width can't be transitioned.
import { useLayoutEffect, useRef } from "react";

/** The sheet's widest where main hasn't said (a work area under 1440 wide). */
export const WIDEST_PX = 420;
/** The sheet's side padding, both sides, and a pixel for rounding so the last word never wraps a
 * frame early. */
const PADDING_PX = 18 * 2 + 1;

/** The sheet's width for a line `naturalPx` wide on one row, held between `least` and `widest`
 * (420px, or 480px from a 1440-wide display, as main says: P7). */
export function sheetWidthPx(naturalPx: number, least: number, widest = WIDEST_PX): number {
  const natural = Number.isFinite(naturalPx) ? Math.max(0, naturalPx) : 0;
  return Math.min(widest, Math.max(least, Math.ceil(natural) + PADDING_PX));
}

/**
 * Sizes the box at `box` to `text`, measured on one row in the box's own type by the mirror at
 * `mirror` (an element holding the text in `data-line`, drawn by CSS and never seen), through
 * `fit` (the natural width in, the box's width out).
 */
export function useMeasuredWidth<Box extends HTMLElement>(
  text: string,
  fit: (naturalPx: number) => number,
) {
  const box = useRef<Box>(null);
  const mirror = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    if (!box.current || !mirror.current) return;
    const natural = mirror.current.getBoundingClientRect().width;
    box.current.style.width = `${fit(natural)}px`;
  }, [text, fit]);
  return { box, mirror };
}

/** The sheet sized to `line` (a `.sheet-mirror` measures it), between `least` and `widest`. */
export function useSheetWidth(line: string, least: number, widest = WIDEST_PX) {
  const { box, mirror } = useMeasuredWidth<HTMLDivElement>(line, (natural) =>
    sheetWidthPx(natural, least, widest),
  );
  return { sheet: box, mirror };
}
