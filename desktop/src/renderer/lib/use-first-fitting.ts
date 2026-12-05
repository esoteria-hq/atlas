// Which of a few texts is the first to fit an element in so many lines.
import { type RefObject, useLayoutEffect, useState } from "react";

const LINE_PX = 16;

/** The index of the first of `texts` that fits `line`'s width in `lines` lines; -1 when none fits,
 * 0 with no layout (a test). Measured again as `box` resizes or the window's fonts arrive. */
export function useFirstFitting(
  texts: readonly string[],
  box: RefObject<HTMLElement | null>,
  line: RefObject<HTMLElement | null>,
  lines: number,
): number {
  const [at, setAt] = useState(0);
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
