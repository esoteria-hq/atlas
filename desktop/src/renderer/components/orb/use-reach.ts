// Reaching for Atlas: a press on the orb, a word typed anywhere on a page, or on Home a pull down.
// The page's own box unfolds round the orb; a page with none has Search or ask.
import { useEffect } from "react";
import { flushSync } from "react-dom";
import { inField } from "../open-layer";
import { overlaid } from "../use-roving-list";
import { $boxesWaiting, $boxOpen, openBox } from "../../store/atlas-box";
import { boxOf, seatNow } from "../../store/orb-seat";

const PULL_PX = 110;
const PULL_MS = 260;

/** Opens the page's box, or Search or ask where it has none. Where a box always stands (a chat,
 * Make) it has the cursor instead. */
export function reach(search: () => void): void {
  const seat = seatNow();
  const field =
    seat?.dataset.orbSeat === "box"
      ? boxOf(seat)?.querySelector<HTMLElement>("textarea, input")
      : null;
  if (field) field.focus({ preventScroll: true });
  else if ($boxesWaiting.get() > 0) openBox();
  else search();
}

/** In a list of choices a letter goes to the choice it begins. */
const choosing = () =>
  document.activeElement?.closest("[role='menu'], [role='listbox'], select") != null;

/** One letter the user typed with nothing held down. */
const isLetter = (event: KeyboardEvent) =>
  event.key.length === 1 &&
  event.key !== " " &&
  event.key !== "/" &&
  !event.metaKey &&
  !event.ctrlKey &&
  !event.altKey &&
  !event.repeat;

/** Words left in the box from before keep to themselves: what is typed now goes after them and a
 * space. */
function afterDraft(): void {
  const field = document.activeElement;
  if (!(field instanceof HTMLTextAreaElement || field instanceof HTMLInputElement)) return;
  const { value, selectionStart, selectionEnd } = field;
  if (!value || selectionStart !== selectionEnd) return;
  const end = value.length;
  if (/\s$/.test(value)) return field.setSelectionRange(end, end);
  field.setRangeText(" ", end, end, "end");
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

export function useReachForAtlas(search: () => void, visit: number): void {
  // A page's box is put away as the user leaves it.
  useEffect(() => () => $boxOpen.set(false), [visit]);
  useEffect(() => {
    // The page has first claim on a letter (an answer's, a list's), so this hears it last of all.
    const last = (event: KeyboardEvent) => {
      if (event.defaultPrevented || overlaid() || choosing()) return;
      // Taken by the page all the same: a question's own field has the cursor for it.
      if (inField(document.activeElement)) return;
      // The box is there and has the cursor before the letter lands, so the letter lands in it.
      flushSync(() => reach(search));
      afterDraft();
    };
    const first = (event: KeyboardEvent) => {
      window.removeEventListener("keydown", last);
      if (event.isComposing || !isLetter(event) || inField(event.target)) return;
      window.addEventListener("keydown", last, { once: true });
    };
    let pulled = 0;
    let at = 0;
    const pull = (event: WheelEvent) => {
      const main = document.querySelector("main");
      const home = main?.querySelector("[data-home]");
      const on = event.target instanceof Element && home?.contains(event.target);
      if (!on || main?.scrollTop !== 0 || event.deltaY >= 0 || event.deltaX !== 0) {
        pulled = 0;
        return;
      }
      pulled = event.timeStamp - at > PULL_MS ? 0 : pulled - event.deltaY;
      at = event.timeStamp;
      if (pulled < PULL_PX || overlaid()) return;
      pulled = 0;
      reach(search);
    };
    window.addEventListener("keydown", first, true);
    window.addEventListener("wheel", pull, { passive: true });
    return () => {
      window.removeEventListener("keydown", first, true);
      window.removeEventListener("keydown", last);
      window.removeEventListener("wheel", pull);
    };
  });
}
