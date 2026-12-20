// Tracks whether a bottom-docked composer fits on one compact row or has wrapped onto multiple.
import { type RefObject, useEffect, useState } from "react";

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
      if (el.value && el.scrollHeight > SINGLE_LINE_MAX_PX) setWrapAt(el.value.length);
    };
    const observer = new ResizeObserver(check);
    observer.observe(el);
    return () => observer.disconnect();
  }, [compact, field]);
  return compact;
}
