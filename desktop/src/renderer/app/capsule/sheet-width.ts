// A box as wide as the line in it, measured, as an intrinsic width can't be transitioned.
import { useLayoutEffect, useRef } from "react";

export const WIDEST_PX = 420;
const PADDING_PX = 18 * 2 + 1;

export function sheetWidthPx(naturalPx: number, least: number, widest = WIDEST_PX): number {
  const natural = Number.isFinite(naturalPx) ? Math.max(0, naturalPx) : 0;
  return Math.min(widest, Math.max(least, Math.ceil(natural) + PADDING_PX));
}

/**
 * Sizes `box` to `text`, measured on one row by `mirror` (an element holding it in `data-line`).
 */
export function useMeasuredWidth<Box extends HTMLElement>(
  text: string,
  least: number,
  widest: number,
  padding: number,
  clearWhenEmpty = false,
) {
  const box = useRef<Box>(null);
  const mirror = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    if (!box.current || !mirror.current) return;
    if (clearWhenEmpty && text === "") {
      box.current.style.width = "";
      return;
    }
    const raw = mirror.current.getBoundingClientRect().width;
    const natural = Number.isFinite(raw) ? Math.max(0, raw) : 0;
    const width = Math.min(widest, Math.max(least, Math.ceil(natural) + padding));
    box.current.style.width = `${width}px`;
  }, [text, least, widest, padding, clearWhenEmpty]);
  return { box, mirror };
}

export function useSheetWidth(line: string, least: number, widest = WIDEST_PX) {
  const { box, mirror } = useMeasuredWidth<HTMLDivElement>(line, least, widest, PADDING_PX, true);
  return { sheet: box, mirror };
}
