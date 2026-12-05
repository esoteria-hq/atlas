// Starting a starter from the command menu: whole, it starts a chat; else it waits in the box.
import { useNavigator } from "../../store/nav";
import { nextFrame } from "../../lib/timers";
import { startSession, useChatStores } from "../session";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import type { ListedStarter } from "./areas";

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

export function useStartStarter(): (starter: ListedStarter) => boolean {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  return (starter) => {
    if (!starter.canRun) return false;
    if (starter.whole && !starter.acts) return startSession(chat, navigator, starter.say);
    const press = notePress();
    chat.startNew();
    unsent.set(null, starter.say);
    navigator.go("session");
    caretToEnd(press);
    return true;
  };
}
