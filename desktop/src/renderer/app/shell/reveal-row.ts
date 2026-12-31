// Brings a row of a page into view when a link in Atlas's answer names it
// (`#atlas/settings/vault/add-login`).
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after, nextFrame } from "../../lib/timers";
import { isPutAway, openBox } from "../../store/atlas-box";

/** Sent to a row as it is revealed, for a row such as a tab that must open to be seen. */
export const REVEALED = "atlas:ui-revealed";

const LOOK_MS = 3000;
const MARK_MS = 2600;

export function revealRow(anchor: string): void {
  const selector = `[data-ui-anchor="${CSS.escape(anchor)}"]`;
  const show = (row: Element) => {
    if (isPutAway(row)) openBox();
    row.dispatchEvent(new Event(REVEALED));
    row.scrollIntoView({
      // What is taller than the view is come to at its start.
      block: row.clientHeight > window.innerHeight * 0.6 ? "start" : "center",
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
