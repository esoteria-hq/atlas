// Whether the user is about: they moved, typed or came back in the last few seconds. What moves
// only to be alive (the orb, the sky) moves while they are, and costs nothing when they are not.
import { atom } from "nanostores";
import { oneTimer } from "../lib/timers";

const RESTS_AFTER_MS = 12_000;

export const $about = atom(true);

/** Follows them for as long as the shell is drawn. */
export function watchForUser(): () => void {
  const rest = oneTimer();
  let heard = 0;
  const away = () => $about.set(false);
  const stir = (event?: Event) => {
    const now = performance.now();
    // A moving hand says so a hundred times a second.
    if (event && $about.get() && now - heard < 500) return;
    heard = now;
    $about.set(true);
    rest.start(RESTS_AFTER_MS, away);
  };
  stir();
  window.addEventListener("pointermove", stir, { passive: true });
  window.addEventListener("wheel", stir, { passive: true });
  window.addEventListener("keydown", stir);
  window.addEventListener("focus", stir);
  window.addEventListener("blur", away);
  return () => {
    rest.cancel();
    window.removeEventListener("pointermove", stir);
    window.removeEventListener("wheel", stir);
    window.removeEventListener("keydown", stir);
    window.removeEventListener("focus", stir);
    window.removeEventListener("blur", away);
  };
}
