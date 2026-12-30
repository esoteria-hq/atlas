// The quick look's place on a page: which piece is up, how it is opened (Space, on the piece under
// the hand or the one the keyboard is on) and where the focus goes when it is set back down.
import { useState } from "react";
import { nextFrame } from "../../../lib/timers";
import { useBareSpace } from "../../../lib/use-bare-space";
import { showOnLane } from "./ShelfPiece";

const NO_ENDS = { left: true, right: true };

/** On what can be looked at, its value the id to look by. */
const LOOK = "data-look";

const pieceOn = (id: string) =>
  document.querySelector<HTMLElement>(`main [${LOOK}="${CSS.escape(id)}"]`);

/** The piece Space means: under the hand while the hand is what moves, else where the focus is. */
function meant(): string | null {
  const at = document.activeElement;
  const focused = at?.matches("[data-roving]") ? at.closest(`[${LOOK}]`) : null;
  const under = document.querySelector(`main [${LOOK}]:hover`);
  // A tab just clicked keeps the focus, but the hand has moved on; only a walking key says
  // keyboard.
  const led = document.documentElement.dataset.keyboard !== undefined;
  const piece = led ? focused : (under ?? focused);
  return piece?.getAttribute(LOOK) ?? null;
}

export type Way = "left" | "right" | "up" | "down";

/** Less apart than this, two pieces are in one row. */
const ROW_PX = 12;

/** The piece beside `id` as they stand on screen: along its own row, or nearest in the row over or
 * under it. A list has one to a row, so its next is the one below. */
function beside(id: string, way: Way): string | null {
  const from = pieceOn(id);
  if (!from) return null;
  const at = from.getBoundingClientRect();
  const all = [...document.querySelectorAll<HTMLElement>(`main [${LOOK}]`)].map((el, order) => ({
    id: el.getAttribute(LOOK),
    order,
    box: el.getBoundingClientRect(),
    self: el === from,
  }));
  const list = !from.closest("[data-walk-lane]");
  const by = way === "right" || way === "down" ? 1 : -1;
  if (list) {
    const here = all.findIndex((one) => one.self);
    return all[here + by]?.id ?? null;
  }
  if (way === "left" || way === "right") {
    const row = all
      .filter(({ box }) => Math.abs(box.top - at.top) < ROW_PX)
      .sort((a, b) => a.box.left - b.box.left || a.order - b.order);
    return row[row.findIndex((one) => one.self) + by]?.id ?? null;
  }
  const middle = at.left + at.width / 2;
  const away = all.filter(({ box }) => (box.top - at.top) * by >= ROW_PX);
  const next = Math.min(...away.map(({ box }) => Math.abs(box.top - at.top)));
  const reach = ({ box }: { box: DOMRect }) => Math.max(0, box.left - middle, middle - box.right);
  return (
    away
      .filter(({ box }) => Math.abs(Math.abs(box.top - at.top) - next) < ROW_PX)
      .sort((a, b) => reach(a) - reach(b))[0]?.id ?? null
  );
}

export function useLook() {
  const [at, setAt] = useState<string | null>(null);
  const [ends, setEnds] = useState(NO_ENDS);
  const [pressed, setPressed] = useState<number | null>(null);
  const up = (id: string | null) => {
    setAt(id);
    if (id) setEnds({ left: !beside(id, "left"), right: !beside(id, "right") });
  };
  const open = (id: string | null) => {
    setPressed(null);
    up(id);
  };
  useBareSpace((when) => {
    const id = meant();
    if (id === null) return false;
    setPressed(when);
    up(id);
    return true;
  });
  return {
    /** The id of the piece that is up, if one is. */
    at,
    /** When Space was pressed for it, by the key's own time; null when a key or a press opened
     * it. */
    pressed,
    open,
    /** Whether nothing stands on either side of it. */
    ends,
    /** On to the piece on that side of it, the page behind keeping it in view; false for none. */
    go: (way: Way) => {
      const id = at && beside(at, way);
      const piece = id ? pieceOn(id) : null;
      if (!id || !piece) return false;
      up(id);
      showOnLane(piece);
      if (!piece.closest("[data-walk-lane]")) piece.scrollIntoView?.({ block: "nearest" });
      return true;
    },
    close: () => {
      setAt(null);
      // Once the look has let go of the focus, its piece takes it.
      nextFrame(() => {
        const piece = at === null ? null : pieceOn(at);
        piece?.querySelector<HTMLElement>("[data-roving]")?.focus({ preventScroll: true });
      });
    },
  };
}
