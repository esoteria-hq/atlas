// Brings a row of a page into view when a link in Atlas's answer names it (`#atlas/settings/vault/
// add-login`, `place-links.ts`): the row is the element marked `data-ui-anchor` with its anchor in
// the app map (`atlas/ui_map.json`). The page may still be drawing, so the row is watched for a
// moment; then it is scrolled to the middle (at once when the rep asks for less motion) and marked
// while it washes in ink. A row that never draws leaves the page as it opened. A row that is a tab
// hears `REVEALED` and opens itself.
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after, nextFrame } from "../../lib/timers";

/** Sent to a row as it is revealed, for a row such as a tab that must open to be seen. */
export const REVEALED = "atlas:ui-revealed";

/** How long a row still drawing (its page reading) is waited for. */
const LOOK_MS = 3000;
/** How long the row stays marked: its wash (`--animate-wash` in main-window.css). */
const MARK_MS = 2600;

export function revealRow(anchor: string): void {
  const selector = `[data-ui-anchor="${CSS.escape(anchor)}"]`;
  const show = (row: Element) => {
    row.dispatchEvent(new Event(REVEALED));
    row.scrollIntoView({
      block: "center",
      behavior: prefersReducedMotion() ? "instant" : "smooth",
    });
    row.setAttribute("data-ui-marked", "");
    after(MARK_MS, () => row.removeAttribute("data-ui-marked"));
  };
  const watch = new MutationObserver(() => {
    const row = document.querySelector(selector);
    if (row) {
      stop();
      show(row);
    }
  });
  const stop = () => {
    watch.disconnect();
    giveUp();
  };
  const giveUp = after(LOOK_MS, stop);
  // From the next frame, once the page the link opened has replaced the one it was on.
  nextFrame(() => {
    const row = document.querySelector(selector);
    if (row) {
      stop();
      show(row);
      return;
    }
    watch.observe(document.body, { childList: true, subtree: true });
  });
}
