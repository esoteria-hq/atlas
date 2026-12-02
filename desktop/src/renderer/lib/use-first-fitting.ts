// Which of a few texts is the first to fit an element in so many lines (a start key's line): the
// element's laid-out size, read before paint and again as its box resizes or the window's fonts
// arrive.
import { type RefObject, useLayoutEffect, useState } from "react";

/** A line's height when the element's own is unknown. */
const LINE_PX = 16;

/** The index of the first of `texts` that fits `line`'s width in `lines` lines, measured with an
 * unseen copy of `line` before the box paints, and again whenever `box` changes size or the
 * window's fonts arrive (a font swapping in changes every width without resizing a fixed box).
 * -1 when none fits. With no layout to ask (a width of 0, a test), 0: the first, the longest. */
export function useFirstFitting(
  texts: readonly string[],
  box: RefObject<HTMLElement | null>,
  line: RefObject<HTMLElement | null>,
  lines: number,
): number {
  const [at, setAt] = useState(0);
  // Compared by value, so a new array of the same texts each render measures nothing again.
  const joined = texts.join("\u0000");
  useLayoutEffect(() => {
    const el = line.current;
    const watched = box.current;
    if (!el || !watched) return;
    const candidates = joined.split("\u0000");
    const fit = () => {
      const width = el.getBoundingClientRect().width;
      if (width <= 0) return setAt(0);
      const height = Number.parseFloat(getComputedStyle(el).lineHeight) || LINE_PX;
      const probe = document.createElement("span");
      probe.className = el.className;
      Object.assign(probe.style, {
        position: "absolute",
        visibility: "hidden",
        left: "0",
        top: "0",
        width: `${width}px`,
      });
      el.parentElement?.appendChild(probe);
      const first = candidates.findIndex((text) => {
        probe.textContent = text;
        return probe.getBoundingClientRect().height <= height * lines + 0.5;
      });
      probe.remove();
      setAt(first);
    };
    fit();
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    watch?.observe(watched);
    const fonts = typeof document !== "undefined" ? document.fonts : undefined;
    let live = true;
    void fonts?.ready.then(() => live && fit());
    fonts?.addEventListener("loadingdone", fit);
    return () => {
      live = false;
      watch?.disconnect();
      fonts?.removeEventListener("loadingdone", fit);
    };
  }, [joined, box, line, lines]);
  return at;
}
