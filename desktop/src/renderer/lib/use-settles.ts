// A question answered just now turns into its one line where it stands: the line's own sheet draws
// in from the height the card had, and a picture of the card goes out over it, so no frame between
// the two is empty. The line may be drawn by the card itself or by the reply that keeps the answer.
import { type RefObject, useLayoutEffect } from "react";
import { prefersReducedMotion } from "./reduced-motion";

interface Left {
  height: number;
  at: number;
  picture: HTMLElement | null;
  /** When its line began to draw in, so one drawn anew elsewhere goes on from there. */
  drawing: number | null;
}

const left = new Map<string, Left>();
/** A card gone longer than this didn't just turn into the line. */
const JUST_NOW_MS = 600;
const DRAWS_IN = { duration: 280, easing: "cubic-bezier(0.32, 0.72, 0, 1)" };

/** What names a thing on screen: its picture answers to none of it. */
const NAMES = ["id", "role", "data-card", "data-question-card", "data-answer", "aria-label"];

function pictureOf(card: HTMLElement): HTMLElement | null {
  const sheet = card.firstElementChild?.cloneNode(true);
  if (!(sheet instanceof HTMLElement)) return null;
  for (const one of [sheet, ...sheet.querySelectorAll("*")])
    for (const name of NAMES) one.removeAttribute(name);
  for (const one of sheet.querySelectorAll("[data-drains]")) one.remove();
  const picture = document.createElement("div");
  picture.className = "card-picture";
  picture.inert = true;
  picture.ariaHidden = "true";
  picture.append(sheet);
  return picture;
}

export function useSettles(
  card: RefObject<HTMLDivElement | null>,
  {
    id,
    open,
    leaving = false,
  }: {
    id: string;
    open: boolean;
    /** Its answer is being sent, so this is how it looks as it goes. */
    leaving?: boolean;
  },
) {
  useLayoutEffect(() => {
    const node = card.current;
    if (!node || !open || typeof node.animate !== "function") return;
    if (leaving)
      left.set(id, {
        height: node.offsetHeight,
        at: performance.now(),
        picture: prefersReducedMotion() ? null : pictureOf(node),
        drawing: null,
      });
    return () => {
      const seen = left.get(id);
      if (seen && leaving) seen.at = performance.now();
    };
  }, [card, id, open, leaving]);
  useLayoutEffect(() => {
    const node = card.current;
    const was = left.get(id);
    const line = node?.querySelector<HTMLElement>("section");
    if (open || !node || !was || !line) return;
    const now = performance.now();
    const past = now - (was.drawing ?? was.at);
    if (past > JUST_NOW_MS || was.height <= line.offsetHeight || !was.picture) return;
    const began = was.drawing ?? now;
    was.drawing = began;
    const from = { height: `${was.height}px` };
    const to = { height: `${line.offsetHeight}px` };
    const { picture } = was;
    const inner = node.firstElementChild;
    if (inner instanceof HTMLElement) inner.append(picture);
    // Its fade goes with its height in one move, so neither can run ahead of the other.
    const moves = [
      line.animate([from, to], DRAWS_IN),
      picture.animate(
        [
          { ...from, opacity: 1 },
          { opacity: 0.85, offset: 0.3 },
          { ...to, opacity: 0 },
        ],
        DRAWS_IN,
      ),
    ];
    for (const move of moves) move.currentTime = now - began;
    const gone = () => picture.remove();
    moves[1]?.finished.then(gone, () => undefined);
  }, [card, id, open]);
}
