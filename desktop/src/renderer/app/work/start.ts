// Starting a starter (FIX-SPEC-R6 S6): a whole sentence starts a new chat with exactly its words;
// an unfinished one opens a new chat with its words in the box, unsent, the caret at the end, for
// the user to finish. Neither sends anything outward. A starter that cannot run starts nothing. A
// whole starter that acts in another app (RULINGS-AREAS S-6) is opened as an unfinished one is: its
// sentence waits in the new chat's box for the user's Return, never starting on the press. The
// area pages start their starters from their own box (AreaBox.tsx); this is the command menu's.
import { useNavigator } from "../../store/nav";
import { nextFrame } from "../../lib/timers";
import { startSession, useChatStores } from "../session";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import type { AreaId, ListedStarter } from "./areas";

/** How many frames the new chat's box is looked for before giving up. */
const BOX_FRAMES = 30;

/** Puts the caret at the end of the new chat's box once the chat has drawn it, by the rule for a
 * wait the start's press began (`focusFree`): focus the user moved since, to the rail or a menu,
 * stays where they put it. */
function caretToEnd(press: PressNote, frames = BOX_FRAMES): void {
  nextFrame(() => {
    const box = document.querySelector<HTMLTextAreaElement>(
      'main textarea[aria-label="Message Atlas"]',
    );
    if (!box) {
      if (frames > 0) caretToEnd(press, frames - 1);
      return;
    }
    if (document.activeElement !== box && !focusFree(box.closest("main"), press)) return;
    box.focus({ preventScroll: true });
    box.setSelectionRange(box.value.length, box.value.length);
  });
}

/** Starts `starter`, one of `area`'s, telling Atlas the area and the starter either way: a chat
 * left waiting for the rest of the sentence tells it with its first message. */
export function useStartStarter(): (starter: ListedStarter, area: AreaId) => boolean {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  return (starter, area) => {
    if (!starter.canRun) return false;
    const from = { area, starter: starter.id };
    if (starter.whole && !starter.acts) return startSession(chat, navigator, starter.say, { from });
    const press = notePress();
    chat.startNew(from);
    unsent.set(null, starter.say);
    navigator.go("session");
    caretToEnd(press);
    return true;
  };
}
