// How a thing on Needs you's tray comes in, and how it grows or shrinks.
import type { Box } from "./tray-cells";

export const MOVE_MS = 300;

/** What a thing said goes out, and what it says now comes in over the end of that. */
const FADE_MS = 140;

export const EASE = "cubic-bezier(0.23, 1, 0.32, 1)";

export function play(
  on: HTMLElement,
  frames: Keyframe[],
  then: () => void,
  how: KeyframeAnimationOptions,
) {
  if (typeof on.animate !== "function") return then();
  const run = on.animate(frames, { fill: "forwards", ...how });
  run.onfinish = then;
  run.oncancel = then;
}

export function enter(cell: HTMLElement) {
  cell.animate(
    [
      { opacity: 0, transform: "translateY(10px)" },
      { opacity: 1, transform: "none" },
    ],
    { duration: MOVE_MS, easing: EASE },
  );
}

/** A thing that grows or shrinks shows it as paper: the sheet goes to its new size, what it said
 * goes out on it, and what it says now comes in, at its own width from the start. */
export function resize(cell: HTMLElement, from: Box, to: Box, said: HTMLElement | undefined) {
  const how = { duration: MOVE_MS, easing: EASE };
  const sheet = document.createElement("i");
  sheet.className = "need-sheet";
  sheet.setAttribute("aria-hidden", "true");
  cell.prepend(sheet);
  cell.dataset.sizing = from.w < to.w ? "up" : "down";
  const cut = `0px ${to.w - from.w}px ${to.h - from.h}px 0px`;
  play(
    sheet,
    [{ inset: cut }, { inset: "0px" }],
    () => {
      sheet.remove();
      if (!cell.querySelector(":scope > .need-sheet")) delete cell.dataset.sizing;
    },
    how,
  );
  if (said) {
    said.style.width = `${from.w}px`;
    said.style.height = `${from.h}px`;
    cell.append(said);
    const small = `inset(0px ${Math.max(0, from.w - to.w)}px ${Math.max(0, from.h - to.h)}px 0px round 16px)`;
    said.animate([{ clipPath: "inset(0px 0px 0px 0px round 16px)" }, { clipPath: small }], how);
    play(said, [{ opacity: 1 }, { opacity: 0 }], () => said.remove(), {
      duration: FADE_MS,
      easing: "linear",
    });
  }
  for (const words of cell.querySelectorAll<HTMLElement>(
    ":scope > .need-open:not(.need-was), :scope > .need-tile:not(.need-was) > *",
  ))
    words.animate([{ opacity: 0 }, { opacity: 1 }], {
      duration: FADE_MS,
      delay: FADE_MS / 2,
      easing: "linear",
      fill: "backwards",
    });
}
