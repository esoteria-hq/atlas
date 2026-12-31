// Where focus goes when the key that was pressed goes with what it did: to what the act was about,
// never to the page's body.
import { nextFrame } from "../../lib/timers";
import { focusFree, notePress } from "../shell/keep-place";

/** The run of `id` next to come, else its card. */
function standing(id: string): HTMLElement | null {
  const run = [...document.querySelectorAll<HTMLElement>('[data-run][data-kind="ahead"]')].find(
    (one) => one.dataset.runOf === id,
  );
  const card = [...document.querySelectorAll<HTMLElement>("[data-of]")].find(
    (one) => one.dataset.of === id,
  );
  return run ?? card?.querySelector<HTMLElement>("[data-roving]") ?? null;
}

/** A read that has landed is drawn within this many frames. */
const DRAWN_FRAMES = 30;

/** Focus goes to `id` once it is drawn, or the page when it isn't, unless the user has put it
 * somewhere since. What was there before the read is drawn over may have it first and go: then it
 * is given again, to what stands there now. */
export function focusOn(id: string | undefined): void {
  const press = notePress();
  let frames = 0;
  let given: HTMLElement | null = null;
  const look = () => {
    const main = document.querySelector("main");
    if (given?.isConnected) {
      if (document.activeElement !== given) return;
    } else {
      if (!focusFree(main, press)) return;
      given = id === undefined ? null : standing(id);
      given?.focus({ preventScroll: true });
    }
    if (++frames < DRAWN_FRAMES) nextFrame(look);
    else if (!given) main?.focus({ preventScroll: true });
  };
  nextFrame(look);
}
