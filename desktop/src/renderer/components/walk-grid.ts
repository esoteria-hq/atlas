// The keyboard on a sideways page of short rows in columns: up and down go through them in order,
// left and right to the row beside, and the lane goes to whichever has focus.
import type { FocusEvent, KeyboardEvent } from "react";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { useRovingList } from "./use-roving-list";

const ROW = "[data-roving]:not(:disabled)";

export function useWalkGrid<E extends HTMLElement>() {
  const { ref, onKeyDown, onFocus } = useRovingList<E>({ fromRest: true, inPageOrder: true });
  return {
    ref,
    onKeyDown: (event: KeyboardEvent<E>) => {
      across(event);
      if (!event.defaultPrevented) onKeyDown(event);
    },
    onFocus: (event: FocusEvent<E>) => {
      onFocus(event);
      if (document.documentElement.dataset.keyboard === undefined) return;
      if (!(event.target instanceof HTMLElement) || !event.target.matches(ROW)) return;
      event.target.scrollIntoView?.({
        block: "nearest",
        inline: "nearest",
        behavior: prefersReducedMotion() ? "instant" : "smooth",
      });
    },
  };
}

/** The row nearest beside `from`, one way or the other, in the first column that has one. */
function rowBeside(
  rows: readonly HTMLElement[],
  from: HTMLElement,
  by: 1 | -1,
): HTMLElement | null {
  const at = from.getBoundingClientRect();
  const beside = rows
    .map((row) => ({ row, box: row.getBoundingClientRect() }))
    .filter(({ box }) => (box.left - at.left) * by > 4);
  const column = Math.min(...beside.map(({ box }) => Math.abs(box.left - at.left)));
  return (
    beside
      .filter(({ box }) => Math.abs(Math.abs(box.left - at.left) - column) < 4)
      .sort((a, b) => Math.abs(a.box.top - at.top) - Math.abs(b.box.top - at.top))[0]?.row ?? null
  );
}

function across(event: KeyboardEvent<HTMLElement>): void {
  const by = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  if (!by || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  const from = event.target;
  if (!(from instanceof HTMLElement) || !from.matches(ROW)) return;
  const to = rowBeside([...event.currentTarget.querySelectorAll<HTMLElement>(ROW)], from, by);
  if (!to) return;
  event.preventDefault();
  to.focus({ preventScroll: true });
}
