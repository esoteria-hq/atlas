// One lit sheet under a row of cells: it glides from the cell it was under to the next, as Lamp
// does between choices, and follows its row's height. A cell is `[data-answer]` in a
// `[data-answer-row]`.
import { type RefObject, useLayoutEffect, useRef } from "react";

export function useSheetUnder(
  tray: RefObject<HTMLDivElement | null>,
  { at, rows, fold }: { at: string | null; rows: readonly number[]; fold: boolean },
) {
  const sheet = useRef<HTMLSpanElement>(null);
  const shape = `${at}:${rows.join("-")}:${fold}`;
  useLayoutEffect(() => {
    const box = tray.current;
    const node = sheet.current;
    if (!box || !node) return;
    const cell = at === null ? null : box.querySelector<HTMLElement>(`[data-answer="${at}"]`);
    const row = cell?.closest<HTMLElement>("[data-answer-row]");
    if (!cell || !row) {
      delete node.dataset.on;
      return;
    }
    const lay = () => {
      const beside = [...row.querySelectorAll("[data-answer]")];
      node.style.setProperty("--place", String(Math.max(0, beside.indexOf(cell))));
      node.style.setProperty("--across", String(Math.max(1, beside.length)));
      node.toggleAttribute("data-folds", row.hasAttribute("data-folds"));
      node.style.top = `${row.offsetTop}px`;
      node.style.height = `${row.offsetHeight}px`;
    };
    if (node.dataset.on === undefined) {
      node.style.transition = "none";
      lay();
      // Read so the browser takes the place as it is before the light comes up there.
      void node.offsetWidth;
      node.style.transition = "";
      node.dataset.on = "";
    } else lay();
    if (typeof ResizeObserver === "undefined") return;
    const sized = new ResizeObserver(() => {
      node.style.top = `${row.offsetTop}px`;
      node.style.height = `${row.offsetHeight}px`;
    });
    sized.observe(row);
    sized.observe(box);
    return () => sized.disconnect();
  }, [tray, at, shape]);
  return sheet;
}
