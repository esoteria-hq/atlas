// Tracks whether a bottom-docked composer fits on one compact row or has wrapped onto multiple.
import { type RefObject, useEffect, useState } from "react";

/** Taller than one line of words and shorter than two, the box's own padding aside. */
const SINGLE_LINE_MAX_PX = 30;
const UNWRAP_MARGIN = 4;

/** Keeps a non-code, non-centered composer on one row until text wraps or contains a newline. */
export function useCompactComposer(
  field: RefObject<HTMLTextAreaElement | null>,
  text: string,
  allowed: boolean,
): boolean {
  const [wrapAt, setWrapAt] = useState<number | null>(null);
  if (
    wrapAt !== null &&
    (!allowed || !text || (!text.includes("\n") && text.length < wrapAt - UNWRAP_MARGIN))
  ) {
    setWrapAt(null);
  }
  const compact = allowed && !text.includes("\n") && wrapAt === null;
  useEffect(() => {
    if (!compact) return;
    const el = field.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const check = () => {
      const { paddingTop, paddingBottom } = getComputedStyle(el);
      const words =
        el.scrollHeight - (parseFloat(paddingTop) || 0) - (parseFloat(paddingBottom) || 0);
      if (el.value && words > SINGLE_LINE_MAX_PX) setWrapAt(el.value.length);
    };
    const observer = new ResizeObserver(check);
    observer.observe(el);
    return () => observer.disconnect();
  }, [compact, field]);
  return compact;
}
