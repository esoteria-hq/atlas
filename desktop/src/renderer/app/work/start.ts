// Starting a starter from the command menu: whole, it starts a chat; else it waits in the box.
import { useNavigator } from "../../store/nav";
import { nextFrame } from "../../lib/timers";
import { startSession, useChatStores } from "../session";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import type { AreaId, ListedStarter } from "./areas";

const BOX_FRAMES = 30;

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
