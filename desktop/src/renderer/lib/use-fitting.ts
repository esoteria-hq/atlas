// How many of a line's chips are whole on it (FIX-SPEC-AREAS A-R24, the start chips; a page ask's
// suggestions): measured where each stands, and again as the line or a chip resizes.
import { useLayoutEffect, useState } from "react";

/** How many of the chips in `line` (its elements matching `chip`) are whole on it; all of them
 * where layout is unknown (a test). The chips keep their room either way, so each is measured
 * where it stands. `labels` names what the chips say, so new ones, even as many, are measured
 * afresh. */
export function useFitting(
  line: { current: HTMLElement | null },
  count: number,
  chip = "[data-start-chip]",
  labels = "",
): number {
  return useMeasuredFitting(line, count, chip, labels) ?? count;
}

/** As `useFitting`, but null until the line has been measured with these chips on it: what is
 * reported as shown waits for it, as the first paint already has only the chips that fit. */
export function useMeasuredFitting(
  line: { current: HTMLElement | null },
  count: number,
  chip: string,
  labels = "",
): number | null {
  const [measured, setMeasured] = useState<{ count: number; labels: string; fit: number } | null>(
    null,
  );
  useLayoutEffect(() => {
    const el = line.current;
    if (!el) return;
    const measure = () => {
      const width = el.clientWidth;
      const chips = [...el.querySelectorAll<HTMLElement>(chip)];
      const fit = width
        ? chips.filter((one) => one.offsetLeft + one.offsetWidth <= width).length
        : count;
      setMeasured((was) =>
        was?.count === count && was.labels === labels && was.fit === fit
          ? was
          : { count, labels, fit },
      );
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    // The line and each chip: a chip grows as its font arrives, after the first measure.
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    for (const one of el.querySelectorAll(chip)) watch.observe(one);
    return () => watch.disconnect();
  }, [line, count, chip, labels]);
  return measured?.count === count && measured.labels === labels ? measured.fit : null;
}
