// What ⌘Z undoes (HIG undo-and-redo; Apple audit item 8, Akash 2026-10-14): every Undo the window
// offers, newest on top, each until its own deadline. A toast's Undo (`toastWithUndo`) and a card's
// five-second yes (`store/voice.ts`) both land here, so a second toast never makes the first's
// Undo unreachable: ⌘Z reaches it until its window runs out. The top entry names the Edit menu's
// item ("Undo Remove tag"), told to main through `window.atlas.menu.setUndo`.
import { atom } from "nanostores";
import { oneTimer } from "../lib/timers";

export interface UndoEntry {
  /** What the undo takes back, a plain verb in sentence case: "Remove tag", "Disconnect Gmail".
   * The menu reads "Undo " before it. */
  label: string;
  undo(): Promise<void> | void;
  /** When it can no longer be undone (ms since the epoch). */
  until: number;
  /** Names the entry, so pushing the same key again replaces it and `dropUndo` can take it off. */
  key?: string;
  /** A toast slot: a later toast in the same slot takes this off, as it takes its toast down. */
  slot?: string;
}

interface Stored extends UndoEntry {
  key: string;
}

/** The stack, oldest first; only entries still inside their window. */
export const $undo = atom<readonly Stored[]>([]);

let nextKey = 1;
const pruneTimer = oneTimer();

/** Keeps only what can still be undone, and wakes at the next deadline to do it again. */
function settle(entries: readonly Stored[], now = Date.now()): void {
  const live = entries.filter((e) => e.until > now);
  if (live.length !== $undo.get().length || live.some((e, i) => e !== $undo.get()[i])) {
    $undo.set(live);
  }
  pruneTimer.cancel();
  if (live.length === 0) return;
  const next = Math.min(...live.map((e) => e.until));
  pruneTimer.start(Math.max(0, next - Date.now()), () => settle($undo.get()));
}

/** Puts an undo on top; returns its key. */
export function pushUndo(entry: UndoEntry): string {
  const key = entry.key ?? `undo:${nextKey++}`;
  const rest = $undo
    .get()
    .filter((e) => e.key !== key && (entry.slot === undefined || e.slot !== entry.slot));
  settle([...rest, { ...entry, key }]);
  return key;
}

/** Takes one entry off without running it (its own Undo button was pressed, or it ran out). */
export function dropUndo(key: string): void {
  if ($undo.get().some((e) => e.key === key)) settle($undo.get().filter((e) => e.key !== key));
}

/** A later toast in this slot superseded every earlier one's Undo. */
export function dropUndoSlot(slot: string): void {
  if ($undo.get().some((e) => e.slot === slot)) settle($undo.get().filter((e) => e.slot !== slot));
}

/** The entry ⌘Z would undo now, or null. */
export function topUndo(now = Date.now()): UndoEntry | null {
  const live = $undo.get().filter((e) => e.until > now);
  return live[live.length - 1] ?? null;
}

/** The Edit menu's words for it: "Undo Remove tag", or null when there is nothing to undo. */
export function undoMenuLabel(entry: UndoEntry | null): string | null {
  return entry ? `Undo ${entry.label}` : null;
}

/** ⌘Z: takes the top entry off and runs it; false when there was nothing left to undo. */
export async function runUndo(now = Date.now()): Promise<boolean> {
  const top = topUndo(now);
  if (!top) {
    settle($undo.get(), now);
    return false;
  }
  settle(
    $undo.get().filter((e) => e !== top),
    now,
  );
  await top.undo();
  return true;
}

/** Empties the stack (tests, and a window signing out). */
export function clearUndo(): void {
  settle([]);
}
