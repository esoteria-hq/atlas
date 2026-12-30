// A card taken by the hand and let go over one of a board's columns (`data-stage`). A copy of it
// follows the pointer, leaning the way it goes, over the board and past the lane's ends; let go, it
// settles where it lands or goes back. Escape puts it back.
import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { type Cancel, nextFrame } from "./timers";

/** The pointer goes this far before a press is a drag. */
const TAKEN_PX = 5;
/** Within this of the lane's end the lane comes along. */
const EDGE_PX = 72;

export function useCardHand({
  board,
  drop,
}: {
  board: { readonly current: HTMLDivElement | null };
  drop: (key: string, stage: string) => void;
}) {
  const [held, setHeld] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const ghost = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  const letGo = useRef<Cancel>(() => undefined);
  useEffect(() => () => letGo.current(), []);

  const take = (event: ReactPointerEvent, key: string) => {
    moved.current = false;
    if (event.button !== 0 || event.pointerType === "touch") return;
    const card = event.currentTarget;
    const from = card.getBoundingClientRect();
    const grip = { x: event.clientX - from.left, y: event.clientY - from.top };
    const at = { x: event.clientX, y: event.clientY };
    const drawn = { x: from.left, y: from.top, lean: 0 };
    const lane = card.closest<HTMLElement>("[data-walk-lane]");
    let on: string | null = null;
    let frame: Cancel | null = null;

    const stageAt = (): string | null => {
      for (const one of board.current?.querySelectorAll<HTMLElement>("[data-stage]") ?? []) {
        const box = one.getBoundingClientRect();
        if (at.x >= box.left && at.x < box.right && at.y > box.top - 40 && at.y < box.bottom + 40)
          return one.dataset.stage ?? null;
      }
      return null;
    };
    const draw = () => {
      const node = ghost.current;
      if (!node) return;
      node.style.transform = `translate3d(${drawn.x}px, ${drawn.y}px, 0) rotate(${drawn.lean}deg)`;
    };
    const step = () => {
      const x = at.x - grip.x;
      const lean = Math.max(-5, Math.min(5, (x - drawn.x) * 0.35));
      drawn.lean += (lean - drawn.lean) * 0.2;
      drawn.x = x;
      drawn.y = at.y - grip.y;
      draw();
      if (lane) {
        const box = lane.getBoundingClientRect();
        const past =
          Math.max(0, at.x - (box.right - EDGE_PX)) - Math.max(0, box.left + EDGE_PX - at.x);
        if (past) lane.scrollLeft += Math.max(-14, Math.min(14, past * 0.25));
      }
      const now = stageAt();
      if (now !== on) {
        on = now;
        setOver(now);
      }
      frame = nextFrame(step);
    };
    const move = (next: PointerEvent) => {
      at.x = next.clientX;
      at.y = next.clientY;
      if (moved.current) return;
      if (Math.hypot(at.x - event.clientX, at.y - event.clientY) < TAKEN_PX) return;
      moved.current = true;
      document.documentElement.dataset.dealHeld = "";
      setHeld(key);
      frame = nextFrame(step);
    };
    const done = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", back);
      window.removeEventListener("keydown", escape, true);
      delete document.documentElement.dataset.dealHeld;
      frame?.();
      setOver(null);
    };
    /** Glides the copy to `to`, then lets the card itself stand there. */
    const settle = (to: DOMRect | undefined, then: () => void) => {
      const node = ghost.current;
      const end = () => {
        setHeld(null);
        then();
      };
      if (!node?.animate || !to || prefersReducedMotion()) return end();
      node.animate(
        [
          { transform: node.style.transform },
          { transform: `translate3d(${to.left}px, ${to.top}px, 0) rotate(0deg)` },
        ],
        { duration: 180, easing: "cubic-bezier(0.23, 1, 0.32, 1)", fill: "forwards" },
      ).onfinish = end;
    };
    const back = () => {
      done();
      settle(card.getBoundingClientRect(), () => undefined);
    };
    const up = () => {
      if (!moved.current) return done();
      const stage = stageAt();
      const list = stage
        ? board.current?.querySelector<HTMLElement>(
            `[data-stage="${CSS.escape(stage)}"] li:last-child`,
          )
        : null;
      done();
      if (!stage || !list || list.contains(card))
        return settle(
          stage && !card.closest(`[data-stage="${CSS.escape(stage)}"]`)
            ? undefined
            : card.getBoundingClientRect(),
          () => stage && drop(key, stage),
        );
      settle(list.getBoundingClientRect(), () => drop(key, stage));
    };
    const escape = (pressed: KeyboardEvent) => {
      if (pressed.key !== "Escape" || !moved.current) return;
      pressed.preventDefault();
      pressed.stopPropagation();
      back();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", back);
    window.addEventListener("keydown", escape, true);
    letGo.current = done;
  };
  return { held, over, ghost, take, dragged: () => moved.current };
}
