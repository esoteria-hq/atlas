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

export function useSheetWidth(line: string, least: number, widest = WIDEST_PX) {
  const { box, mirror } = useMeasuredWidth<HTMLDivElement>(line, (natural) =>
    sheetWidthPx(natural, least, widest),
  );
  return { sheet: box, mirror };
}
