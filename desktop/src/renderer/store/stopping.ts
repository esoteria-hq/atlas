// Work the user stopped, kept back for as long as the note that says so stands: off every list and
// count at once, and stopped only when the note goes with its Undo not pressed.
import { atom } from "nanostores";
import { toastWithUndo, UNDO_TOAST_MS } from "../components/toast";

/** The ids of the work being stopped (`useNeeds` leaves them out). */
export const $stopping = atom<ReadonlySet<string>>(new Set());

/** Takes the work off now and runs `stop` once the note has gone. Undo puts it back, and nothing
 * was asked of Atlas; `undone` then takes the user back to it. `stop` says itself why it
 * couldn't. */
export function stopAfterNote(
  id: string,
  title: string,
  stop: () => Promise<unknown>,
  undone?: () => void,
): void {
  if ($stopping.get().has(id)) return;
  $stopping.set(new Set([...$stopping.get(), id]));
  const back = () => $stopping.set(new Set([...$stopping.get()].filter((one) => one !== id)));
  toastWithUndo(
    `Stopping “${title}”.`,
    {
      label: "Stop this task",
      run: () => {
        back();
        undone?.();
      },
    },
    { undoMs: UNDO_TOAST_MS, onExpire: () => void stop().finally(back) },
  );
}
