// Atlas's box: put away while Atlas is up in the sky, and opened by reaching for them (a press on
// the orb, a word typed anywhere, a pull down on Home). A page's own box stands ready behind it; a
// page with none opens Search or ask instead (components/orb/use-reach.ts).
import { flushSync } from "react-dom";
import { atom } from "nanostores";

export const $boxOpen = atom(false);

/** How many boxes wait on this page to be opened. */
export const $boxesWaiting = atom(0);

/** Where a page's box opens, over the page, and where its first words to say float; the shell's. */
export const $boxHost = atom<HTMLElement | null>(null);
export const $saysHost = atom<HTMLElement | null>(null);

/** Opens the page's box now, so whoever asks may write in it or put the cursor there. */
export const openBox = (): void => flushSync(() => $boxOpen.set(true));

/** Whether `node` stands in a page's box that is put away. */
export const isPutAway = (node: Element): boolean =>
  node.closest("[data-ask-float]:not([data-open])") !== null;

export function waitToOpen(): () => void {
  $boxesWaiting.set($boxesWaiting.get() + 1);
  return () => {
    $boxesWaiting.set($boxesWaiting.get() - 1);
    // A page drawing its box afresh, for the next thing it shows, leaves it open.
    queueMicrotask(() => $boxesWaiting.get() === 0 && $boxOpen.set(false));
  };
}
