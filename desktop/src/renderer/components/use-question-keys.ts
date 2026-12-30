// The keyboard on a question: its letters while the user is on its card (in a chat, from the page
// too); and Escape, which takes back an answer still waiting to go
// before it closes, leaves or stops anything.
import { type RefObject, useEffect, useEffectEvent } from "react";
import { atRest, overlaid } from "./use-roving-list";

const CARD = "[data-question-card]";

/** The chat's message box, empty and with nothing staged to go with a message. */
function isEmptyBox(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLTextAreaElement) || target.value !== "") return false;
  const box = target.closest("form[data-composer-layout]");
  return !!box && !box.querySelector('[aria-label^="Remove"]');
}

export function useQuestionKeys(
  card: RefObject<HTMLElement | null>,
  {
    live,
    lit,
    onKey,
    onBoxKey,
    onTakeBack,
    leaves,
    onLeave,
  }: {
    live: boolean;
    /** `anywhere`: it answers from any key or row outside other cards; `card`: only on it. */
    lit: "anywhere" | "card";
    /** `words`: a sentence may be started with it, not only an answer given. */
    onKey: (event: KeyboardEvent, words: boolean) => void;
    /** A key pressed in the empty message box; true when the question took it. Null where the box
     * is only the box. */
    onBoxKey: ((event: KeyboardEvent) => boolean) | null;
    /** The question is answered or put away, so its card goes. */
    leaves: boolean;
    /** Gives the keyboard its next place when the card that goes had it. */
    onLeave: () => void;
    /** Takes back the answer on its way; none while there is none. */
    onTakeBack: (() => void) | null;
  },
): void {
  useEffect(() => {
    if (!live) return;
    const hears = (event: KeyboardEvent): "words" | "letters" | false => {
      const node = card.current;
      const target = event.target instanceof Element ? event.target : null;
      const on = target?.closest(CARD);
      if (!node || overlaid()) return false;
      if (on) return on === node && "words";
      if (target?.closest("[data-card]")) return false;
      return lit === "anywhere" && "letters";
    };
    const press = (event: KeyboardEvent) => {
      const heard = !event.defaultPrevented && hears(event);
      if (heard) onKey(event, heard === "words");
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
  useEffect(() => {
    if (!onBoxKey) return;
    const box = (event: KeyboardEvent) => {
      if (event.isComposing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (!isEmptyBox(event.target) || overlaid() || !onBoxKey(event)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
    };
    window.addEventListener("keydown", box, true);
    return () => window.removeEventListener("keydown", box, true);
  });
  const leave = useEffectEvent(() => {
    if (card.current?.contains(document.activeElement) || atRest()) onLeave();
  });
  useEffect(() => {
    if (leaves) leave();
  }, [leaves]);
  useEffect(() => {
    if (!onTakeBack) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || overlaid()) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      onTakeBack();
    };
    window.addEventListener("keydown", escape, true);
    return () => window.removeEventListener("keydown", escape, true);
  });
}
