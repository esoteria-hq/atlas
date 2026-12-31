// A row that goes sideways, in the hand: it can be pulled and thrown with a mouse, and says which
// of its ends has more (`data-more-left`, `data-more-right`).
import { type RefObject, useLayoutEffect } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { type Cancel, nextFrame } from "./timers";

/** How far the hand moves before a press is a pull. */
const PULL_PX = 6;
const FRICTION = 0.93;
/** A row's own room at its ends (side-row.css). */
const EDGE_PX = 12;

/** The least move sideways that shows `thing` whole. */
function bring(row: HTMLElement, thing: Element) {
  const box = thing.getBoundingClientRect();
  const { left, right } = row.getBoundingClientRect();
  const by = box.left < left + EDGE_PX ? box.left - left - EDGE_PX : box.right - right + EDGE_PX;
  if (box.left >= left + EDGE_PX && by <= 0) return;
  row.scrollBy?.({ left: by, behavior: prefersReducedMotion() ? "auto" : "smooth" });
}

/** The row as tall as the tallest thing in view, with its own room over and under it
 * (side-row.css):
 * one past the end leaves no hole under those that aren't, and isn't seen by its edge. */
function fitToView(row: HTMLElement): void {
  const { left, right } = row.getBoundingClientRect();
  let tall = 0;
  for (const thing of row.children) {
    const box = thing.getBoundingClientRect();
    const seen = box.right > left + 24 && box.left < right - 24;
    thing.toggleAttribute("data-out", !seen);
    if (seen) tall = Math.max(tall, box.height);
  }
  if (tall) row.style.height = `${Math.ceil(tall) + 18}px`;
}

/** `fits`: the row's height is what is in view, for cards that differ in theirs. */
export function usePulledRow(row: RefObject<HTMLDivElement | null>, pulls = true, fits = false) {
  // Before the first paint, and before the chat round it finds its own place to stand.
  useLayoutEffect(() => {
    const node = row.current;
    if (!node) return;
    let from: { x: number; at: number } | null = null;
    let pulled = false;
    let speed = 0;
    let glide: Cancel | null = null;
    const ends = () => {
      node.toggleAttribute("data-more-left", node.scrollLeft > 4);
      node.toggleAttribute(
        "data-more-right",
        node.scrollLeft < node.scrollWidth - node.clientWidth - 4,
      );
      if (fits) fitToView(node);
    };
    const down = (event: PointerEvent) => {
      glide?.();
      pulled = false;
      if (!pulls || event.button !== 0 || event.pointerType !== "mouse") return;
      if (node.scrollWidth <= node.clientWidth + 1) return;
      from = { x: event.clientX, at: node.scrollLeft };
      speed = 0;
    };
    const move = (event: PointerEvent) => {
      if (!from) return;
      const by = event.clientX - from.x;
      if (!pulled && Math.abs(by) < PULL_PX) return;
      if (!pulled) node.dataset.pulled = "";
      pulled = true;
      speed = event.movementX;
      node.scrollLeft = from.at - by;
    };
    const up = () => {
      from = null;
      delete node.dataset.pulled;
      if (!pulled || prefersReducedMotion()) return;
      const go = () => {
        speed *= FRICTION;
        node.scrollLeft -= speed;
        glide = Math.abs(speed) > 0.5 ? nextFrame(go) : null;
      };
      glide = nextFrame(go);
    };
    // The press that pulled the row opens nothing.
    const click = (event: MouseEvent) => {
      if (!pulled) return;
      pulled = false;
      event.preventDefault();
      event.stopPropagation();
    };
    const drag = (event: Event) => {
      if (pulls) event.preventDefault();
    };
    node.addEventListener("scroll", ends, { passive: true });
    node.addEventListener("pointerdown", down);
    node.addEventListener("click", click, true);
    node.addEventListener("dragstart", drag);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(ends);
    sized?.observe(node);
    if (fits) for (const thing of node.children) sized?.observe(thing);
    const changed = new MutationObserver(ends);
    changed.observe(node, { childList: true, subtree: true });
    // The card the light goes to may stand past the end.
    const lit = new MutationObserver((moves) => {
      for (const { target } of moves)
        if (target instanceof Element && target.getAttribute("aria-current") === "true")
          bring(node, target);
    });
    lit.observe(node, { subtree: true, attributeFilter: ["aria-current"] });
    ends();
    return () => {
      glide?.();
      node.removeEventListener("scroll", ends);
      node.removeEventListener("pointerdown", down);
      node.removeEventListener("click", click, true);
      node.removeEventListener("dragstart", drag);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      sized?.disconnect();
      changed.disconnect();
      lit.disconnect();
    };
  }, [row, pulls, fits]);
}
