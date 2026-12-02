// Every Not now's toast (GLOSSARY: Card attention): it says when the card is back, and its Undo
// brings the card back now, as Needs you's Set aside list does, so a mistaken Not now costs one
// press.
import { setAsideWords } from "../../../shared/card-outcome";
import { toast, toastWithUndo } from "../../components/toast";
import { attempt } from "../../lib/attempt";

const NOT_BACK = "Atlas couldn't bring it back, so it stays set aside.";

/** `untilAt`: when the card is back (seconds), on the user's clock (`zone`). `bringBack`: the same
 * card's back_now, rejecting when the engine didn't take it. */
export function toastSetAside(
  untilAt: number,
  zone: string | undefined,
  bringBack: () => Promise<unknown>,
): void {
  toastWithUndo(setAsideWords(untilAt, Date.now(), zone), {
    label: "Not now",
    run: () =>
      void attempt(bringBack()).then((back) => {
        if (!back.ok) toast(NOT_BACK);
      }),
  });
}
