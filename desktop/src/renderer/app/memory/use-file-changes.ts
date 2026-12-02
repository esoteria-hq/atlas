// What the memory files change (old Atlas apps/desktop/src/renderer/views/atlas/MemoryScreen.tsx
// `MemoryDetails`; old Atlas ADR-1835): a line removed from About you, Context or
// Preferences stays where it was, struck, with Undo; a line added to a section; Facts' lines
// corrected and removed (Undo in the toast), Your voice's taken off or said the user's way, and How
// you sell's answers saved; a line Atlas heard from someone else kept or dismissed. Each says what
// happened, to a screen reader or in a toast as old Atlas
// did, and a refusal says why in old Atlas's words for that change.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  type AddableFile,
  MEMORY_KEY,
  type MemoryFile,
  type MemoryRefusal,
  refusalOf,
  refusedInWords,
  type ShownLine,
  vaultSaid,
} from "../../api/memory";
import { useSources } from "../../api/sources";
import { toast, toastWithUndo, usePassingStatus } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { lineSaid } from "./memory-words";
import { OFF } from "./memory-parts";

/** A line removed on this visit: its file, its words (stored and shown), where it stood, and what
 * puts it back. */
export interface Gone extends ShownLine {
  file: MemoryFile;
  at: number;
  undo: string;
}

/** What a refused change says, by why it was refused. */
type Refused = (refusal: MemoryRefusal | null) => string;

const REWRITING = "Your company file is being rewritten. Try again in a moment.";
const OUTSIDE = "Your memory file was changed outside Atlas, so Atlas left it as it is.";

const removeRefused: Refused = (r) =>
  r === "outside"
    ? OUTSIDE
    : r === "rewriting"
      ? REWRITING
      : "Atlas couldn't remove that just now. Try again in a moment.";

const undoRefused =
  (file: MemoryFile): Refused =>
  (r) =>
    r === "rewriting" || (r === "full" && file === "business")
      ? REWRITING
      : r === "full"
        ? "Your memory is full. Remove a line first, then undo this one."
        : r === "outside"
          ? OUTSIDE
          : "Atlas couldn't put that back just now. Try again in a moment.";

const addRefused =
  (file: AddableFile): Refused =>
  (r) =>
    r === "full"
      ? file === "preferences"
        ? "Your preferences are full. Remove one first, then add this one."
        : "Your memory is full. Remove a line first, then add this one."
      : r === "outside"
        ? `${OUTSIDE} Nothing was added.`
        : r === "oneSentence"
          ? "Atlas keeps one plain sentence a line. Try it as one sentence."
          : r === "rewriting"
            ? REWRITING
            : "Atlas couldn't keep that just now. What you typed is still here.";

/** Facts or your voice, which Atlas also writes: a line there changed since it was read. */
const lockRefused =
  (what: string): Refused =>
  (r) =>
    r === "rewriting"
      ? REWRITING
      : r === "changed"
        ? `That line changed since you opened it. Here is ${what} as it reads now.`
        : "Atlas couldn't save that just now. Try again in a moment.";

const correctRefused: Refused = (r) =>
  r === "changed"
    ? "That line changed since you opened it. Here are your facts as they read now; your words are still in the box."
    : r === "rewriting"
      ? "Your company file is being rewritten. Try again in a moment; your words are still here."
      : r === "oneSentence"
        ? "That reads the same as the line. Say what's right instead."
        : "Atlas couldn't save that just now. Your words are still here.";

const sellRefused: Refused = (r) =>
  r === "rewriting"
    ? "Your company file is being rewritten. Try again in a moment; your words are still here."
    : r === "oneSentence"
      ? "Keep the answer on one line. Your words are still here."
      : "Atlas couldn't save that just now. Your words are still here.";

/** What each change on its way is called, so its own key rests until it lands. */
export const busyKey = {
  archive: (undo: string) => `archive:${undo}`,
  remove: (file: MemoryFile, text: string) => `remove:${file}:${text}`,
  undo: (file: MemoryFile, text: string) => `undo:${file}:${text}`,
  add: (file: AddableFile) => `add:${file}`,
  fix: (file: MemoryFile, text: string) => `fix:${file}:${text}`,
  off: (file: MemoryFile, text: string) => `off:${file}:${text}`,
  sell: (key: string) => `sell:${key}`,
  heard: (key: string) => `heard:${key}`,
};

const heardRefused: Refused = (r) =>
  r === "changed"
    ? "That line was already kept or dismissed. Here is what Atlas heard as it is now."
    : r === "full"
      ? "Your memory is full. Remove a line first, then keep this one."
      : r === "outside"
        ? `${OUTSIDE} Nothing was kept.`
        : r === "oneSentence"
          ? "That file already has a line like it. Correct that one instead."
          : "Atlas couldn't do that just now. Try again in a moment.";

/** One change at a time, read again after; true once it landed (else the toast says why). `busy`
 * names the change on its way. */
function useChange() {
  const queries = useQueryClient();
  const offline = useOffline();
  const [busy, setBusy] = useState<string | null>(null);
  // Each change's words for the page's hidden status line, said once and then gone.
  const [said, setSaid] = usePassingStatus();
  const reread = () => queries.invalidateQueries({ queryKey: MEMORY_KEY });
  const change = async (
    key: string,
    act: () => Promise<void>,
    refused: Refused,
    offWords = OFF,
  ) => {
    if (offline) {
      toast(offWords);
      return false;
    }
    setBusy(key);
    const acted = await attempt(act());
    if (!acted.ok) {
      const refusal = refusalOf(acted.error);
      toast(vaultSaid(refusal) ?? refusedInWords(acted.error) ?? refused(refusal));
    }
    await reread();
    setBusy(null);
    return acted.ok;
  };
  return { busy, said, setSaid, reread, change };
}

/** Changes with their Undo in the toast: a line of Facts or Your voice taken off, or a line
 * of Your voice said the user's way. */
function useUndoable({ change, setSaid, reread }: ReturnType<typeof useChange>) {
  const sources = useSources();
  const withUndo = (
    file: "business" | "voice",
    undo: string | null,
    done: string,
    what: string,
    label: string,
  ) =>
    toastWithUndo(done, {
      label,
      run: () =>
        void (undo === null ? Promise.resolve() : sources.restoreLine(file, undo))
          .then(reread)
          .catch((failure: unknown) => {
            const refusal = refusalOf(failure);
            toast(vaultSaid(refusal) ?? refusedInWords(failure) ?? lockRefused(what)(refusal));
          }),
    });
  return {
    takeOff: (file: "business" | "voice", { text, shown }: ShownLine, done: string, what: string) =>
      change(
        busyKey.off(file, text),
        async () => {
          withUndo(file, await sources.removeLine(file, text), done, what, "Remove line");
          setSaid(`Removed: ${lineSaid(shown)}`);
        },
        lockRefused(what),
      ),
    sayItYourWay: (line: string, to: string) =>
      change(
        busyKey.off("voice", line),
        async () => {
          const undo = await sources.fixLine("voice", line, cap(to.trim()));
          withUndo(
            "voice",
            undo,
            "Corrected. Atlas writes it your way from now on.",
            "your voice",
            "Correct line",
          );
          setSaid(`Corrected: ${lineSaid(to)}`);
        },
        lockRefused("your voice"),
      ),
  };
}

export function useFileChanges() {
  const sources = useSources();
  const base = useChange();
  const { change, setSaid } = base;
  const [gone, setGone] = useState<readonly Gone[]>([]);
  return {
    gone,
    busy: base.busy,
    said: base.said,
    restoreArchived: (shown: string, undo: string) =>
      change(
        busyKey.archive(undo),
        async () => {
          await sources.restoreMemory(undo);
          toast("Restored. Atlas reads it at the start of every session.");
          setSaid(`Restored: ${lineSaid(shown)}`);
        },
        (r) =>
          r === "full"
            ? "Your memory is full. The fact is still archived; remove a line before restoring it."
            : r === "changed"
              ? "That archived fact changed. Here is Archived memory as it reads now."
              : "Atlas couldn't restore that just now. The fact is still archived.",
      ),
    ...useUndoable(base),
    /** Removes a line, which stays where it stood (`at`), struck, with Undo. */
    remove: (file: MemoryFile, { text, shown }: ShownLine, at: number) =>
      change(
        busyKey.remove(file, text),
        async () => {
          const undo = await sources.removeLine(file, text);
          if (undo === null) {
            toast("Atlas had already let that line go.");
            return;
          }
          setGone((all) => [
            ...all.filter((g) => g.file !== file || g.text !== text),
            { file, text, shown, at, undo },
          ]);
          setSaid(
            `Removed: ${lineSaid(shown)} Atlas stops using it. Undo, in its place, puts it back.`,
          );
        },
        removeRefused,
      ),
    undo: (g: Gone, where: string) =>
      change(
        busyKey.undo(g.file, g.text),
        async () => {
          await sources.restoreLine(g.file, g.undo);
          setGone((all) => all.filter((other) => other !== g));
          setSaid(`Undone: ${lineSaid(g.shown)} Back in ${where}.`);
        },
        undoRefused(g.file),
      ),
    /** Adds a line to a section, said in `done`; true once Atlas has it. */
    add: (file: AddableFile, text: string, done: string) =>
      change(
        busyKey.add(file),
        async () => {
          const answer = await sources.addLine(file, cap(text.trim()));
          toast(answer === "already" ? "Atlas already has that line." : done);
        },
        file === "business" ? lockRefused("your facts") : addRefused(file),
        `${OFF} What you typed stays here.`,
      ),
    /** A line of Facts put right, kept through every rewrite. True once Atlas has it. */
    correct: (from: string, to: string) =>
      change(
        busyKey.fix("business", from),
        async () => {
          await sources.fixLine("business", from, cap(to.trim()));
          toast(
            "Corrected. Atlas keeps your version through every rewrite; the old line is under Dropped.",
          );
          setSaid(`Corrected: ${lineSaid(to)} The old line is under Dropped.`);
        },
        correctRefused,
        `${OFF} What you typed stays here.`,
      ),
    saveSelling: (key: string, value: string) =>
      change(busyKey.sell(key), () => sources.saveSelling(key, value.trim()), sellRefused),
    /** Keeps a line Atlas heard: it enters its file, still said to be the sender's. */
    keepHeard: (key: string, shown: string) =>
      change(
        busyKey.heard(key),
        async () => {
          await sources.keepHeard(key);
          toast("Kept. Atlas reads it at the start of every session.");
          setSaid(`Kept: ${lineSaid(shown)}`);
        },
        heardRefused,
      ),
    /** Takes a line Atlas heard off the list; memory stays as it was. */
    dismissHeard: (key: string, shown: string) =>
      change(
        busyKey.heard(key),
        async () => {
          await sources.dismissHeard(key);
          setSaid(`Dismissed: ${lineSaid(shown)} Atlas won't keep it.`);
        },
        heardRefused,
      ),
  };
}

export type FileChanges = ReturnType<typeof useFileChanges>;
