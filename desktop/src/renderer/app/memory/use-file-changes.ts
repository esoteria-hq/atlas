// What the memory files change, each change said to a screen reader or in a toast.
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
import { useMemoryApi } from "../../api/engine-memory";
import { toast, toastWithUndo, usePassingStatus } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { lineSaid } from "./memory-words";
import { OFF } from "./memory-parts";

export interface Gone extends ShownLine {
  file: MemoryFile;
  at: number;
  undo: string;
}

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

export const busyKey = {
  archive: (undo: string) => `archive:${undo}`,
  remove: (file: MemoryFile, text: string) => `remove:${file}:${text}`,
  undo: (file: MemoryFile, text: string) => `undo:${file}:${text}`,
  add: (file: AddableFile) => `add:${file}`,
  fix: (file: MemoryFile, text: string) => `fix:${file}:${text}`,
  off: (file: MemoryFile, text: string) => `off:${file}:${text}`,
  sell: (key: string) => `sell:${key}`,
  heard: (key: string) => `heard:${key}`,
  refreshVoice: () => "refresh:voice",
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

function useChange() {
  const queries = useQueryClient();
  const offline = useOffline();
  const [busy, setBusy] = useState<string | null>(null);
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

function useUndoable({ change, setSaid, reread }: ReturnType<typeof useChange>) {
  const memoryApi = useMemoryApi();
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
        void (undo === null ? Promise.resolve() : memoryApi.restoreLine(file, undo))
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
          withUndo(file, await memoryApi.removeLine(file, text), done, what, "Remove line");
          setSaid(`Removed: ${lineSaid(shown)}`);
        },
        lockRefused(what),
      ),
    sayItYourWay: (line: string, to: string) =>
      change(
        busyKey.off("voice", line),
        async () => {
          const undo = await memoryApi.fixLine("voice", line, cap(to.trim()));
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
  const memoryApi = useMemoryApi();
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
          await memoryApi.restoreMemory(undo);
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
    remove: (file: MemoryFile, { text, shown }: ShownLine, at: number) =>
      change(
        busyKey.remove(file, text),
        async () => {
          const undo = await memoryApi.removeLine(file, text);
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
          await memoryApi.restoreLine(g.file, g.undo);
          setGone((all) => all.filter((other) => other !== g));
          setSaid(`Undone: ${lineSaid(g.shown)} Back in ${where}.`);
        },
        undoRefused(g.file),
      ),
    add: (file: AddableFile, text: string, done: string) =>
      change(
        busyKey.add(file),
        async () => {
          const answer = await memoryApi.addLine(file, cap(text.trim()));
          toast(answer === "already" ? "Atlas already has that line." : done);
        },
        file === "business" ? lockRefused("your facts") : addRefused(file),
        `${OFF} What you typed stays here.`,
      ),
    correct: (from: string, to: string) =>
      change(
        busyKey.fix("business", from),
        async () => {
          await memoryApi.fixLine("business", from, cap(to.trim()));
          toast(
            "Corrected. Atlas keeps your version through every rewrite; the old line is under Dropped.",
          );
          setSaid(`Corrected: ${lineSaid(to)} The old line is under Dropped.`);
        },
        correctRefused,
        `${OFF} What you typed stays here.`,
      ),
    saveSelling: (key: string, value: string) =>
      change(busyKey.sell(key), () => memoryApi.saveSelling(key, value.trim()), sellRefused),
    keepHeard: (key: string, shown: string) =>
      change(
        busyKey.heard(key),
        async () => {
          await memoryApi.keepHeard(key);
          toast("Kept. Atlas reads it at the start of every session.");
          setSaid(`Kept: ${lineSaid(shown)}`);
        },
        heardRefused,
      ),
    dismissHeard: (key: string, shown: string) =>
      change(
        busyKey.heard(key),
        async () => {
          await memoryApi.dismissHeard(key);
          setSaid(`Dismissed: ${lineSaid(shown)} Atlas won't keep it.`);
        },
        heardRefused,
      ),
    refreshVoice: () =>
      change(
        busyKey.refreshVoice(),
        async () => {
          const status = await memoryApi.refreshVoice();
          const note =
            status === "started"
              ? "Refreshing your voice from sent mail and edits."
              : status === "already_running"
                ? "Your voice is already refreshing."
                : status === "no_mail"
                  ? "Connect an email account first so Atlas can read how you write."
                  : "Your voice can't refresh right now.";
          toast(note);
          setSaid(note);
        },
        () => "Atlas couldn't refresh your voice just now. Try again in a moment.",
      ),
  };
}

export type FileChanges = ReturnType<typeof useFileChanges>;
