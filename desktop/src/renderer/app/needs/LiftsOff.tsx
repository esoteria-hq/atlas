// The open card. One that has been answered lifts off as the next one takes its place, up for a yes
// and down when it was put off or turned down. React has taken the card away by then, so what lifts
// is a picture of it, unseen by a screen reader.
import { useState } from "react";
import { nextFrame } from "../../lib/timers";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { stoodAt } from "./tray-motion";

const LIFT_MS = 220;

/** Called as the open card of `key` leaves the page, while it still stands on it. A card only shut
 * or passed over is still listed a frame later, and stays where it is. */
function liftOff(card: HTMLElement, key: string): void {
  const page = card.closest("main");
  const box = stoodAt(key) ?? card.getBoundingClientRect();
  if (!page || !box.width || prefersReducedMotion() || typeof card.animate !== "function") return;
  // What the page itself is drawn in: gone, the user went elsewhere, and nothing lifts there.
  const drawnIn = [...page.children].find((child) => child.contains(card));
  const picture = card.cloneNode(true);
  if (!(picture instanceof HTMLElement)) return;
  picture.removeAttribute("data-need");
  picture.removeAttribute("data-need-cell");
  for (const named of picture.querySelectorAll("[id], [data-card], [data-need-row]")) {
    named.removeAttribute("id");
    named.removeAttribute("data-need-row");
    named.removeAttribute("data-card");
  }
  picture.setAttribute("aria-hidden", "true");
  picture.inert = true;
  picture.classList.remove("lands");
  const cell = card.closest<HTMLElement>("[data-need-cell]");
  // A card flicked away has already gone.
  if (cell?.dataset.away !== undefined) return;
  const by = !cell ? -18 : cell.dataset.goes === "down" ? 72 : -72;
  Object.assign(picture.style, {
    position: "fixed",
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    height: `${box.height}px`,
    margin: "0",
    zIndex: "3",
    visibility: "hidden",
    pointerEvents: "none",
  });
  page.append(picture);
  nextFrame(() => {
    const named = CSS.escape(key);
    const listed = document.querySelector(`[data-need="${named}"], [data-need-row="${named}"]`);
    if (listed || !drawnIn?.isConnected) return picture.remove();
    picture.style.visibility = "visible";
    const lift = picture.animate(
      [
        { transform: "none", opacity: 1 },
        { transform: `translateY(${by}px)${cell ? "" : " rotate(-0.4deg)"}`, opacity: 0 },
      ],
      {
        duration: cell ? 150 : LIFT_MS,
        easing: "cubic-bezier(0.23, 1, 0.32, 1)",
        fill: "forwards",
      },
    );
    lift.onfinish = () => picture.remove();
    lift.oncancel = () => picture.remove();
  });
}

/** Stands inside the open card, or the tile, of `need`, unseen, and lifts it once as it goes. */
export function LiftsOff({ need }: { need: string }) {
  // One function for the card's whole stay: a new one each time it is drawn would lift it each
  // time.
  const [stands] = useState(() => (mark: HTMLSpanElement | null) => {
    const open = mark?.closest<HTMLElement>("[data-need]");
    const cell = mark?.closest<HTMLElement>("[data-need-cell]");
    return () => {
      if (open) liftOff(open, need);
      // A tile lifts only when one of its own keys was pressed.
      else if (cell?.dataset.goes) liftOff(cell, need);
    };
  });
  return <span ref={stands} hidden />;
}
