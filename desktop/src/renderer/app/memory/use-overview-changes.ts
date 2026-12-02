// What the Memory overview changes (old Atlas apps/desktop/src/renderer/views/atlas/
// MemoryOverview.tsx; old Atlas ADR-2098): a memory edited wherever Atlas keeps it, removed with
// Undo in its place, and something new remembered in About you or in what Atlas remembers. A
// change that doesn't land keeps the user's words and says why; what happened is said once to a
// screen reader, not in a toast, and goes as a toast would.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  MEMORY_KEY,
  type MemoryPoint,
  refusalOf,
  refusedInWords,
  vaultSaid,
} from "../../api/memory";
import { useSources } from "../../api/sources";
import { usePassingStatus } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";

/** A memory removed on this visit, and what puts it back. */
export interface Removed {
  point: MemoryPoint;
  undo: string;
}

/** Why a change didn't land, with the rep's words still in the box. */
function failedWords(error: unknown): string {
  const refusal = refusalOf(error);
  const vault = vaultSaid(refusal);
  if (vault) return `${vault} Your words are still here.`;
  if (refusal === "changed" || refusal === "full")
    return "This memory changed or is full. Your words are still here. Refresh and try again.";
  if (refusal === "outside")
    return "The memory file was changed outside Atlas. Your words are still here.";
  const engineSaid = refusedInWords(error);
  if (engineSaid) return `${engineSaid} Your words are still here.`;
  return "Atlas couldn't save that change. Your words are still here. Try again.";
}

export function useOverviewChanges() {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [edit, setEdit] = useState<{ point: MemoryPoint; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [gone, setGone] = useState<Removed[]>([]);
  // Each change's words for the page's hidden status line, said once and then gone.
  const [said, setSaid] = usePassingStatus();
  const reread = () => queries.invalidateQueries({ queryKey: MEMORY_KEY });

  /** One change at a time: the error cleared, then the memory read again whatever happened. */
  const change = async (act: () => Promise<void>) => {
    if (busy || offline) return;
    setBusy(true);
    setError("");
    const acted = await attempt(act());
    if (!acted.ok) setError(failedWords(acted.error));
    await reread();
    setBusy(false);
  };

  return {
    edit,
    busy,
    error,
    gone,
    said,
    /** Opens a memory's words to edit (a selling answer's own words, not its label). */
    open: (point: MemoryPoint) => {
      setError("");
      setEdit({ point, text: point.raw ?? point.shown });
    },
    setText: (text: string) => setEdit((was) => (was ? { ...was, text } : was)),
    cancel: () => {
      setEdit(null);
      setError("");
    },
    /** A whole page saved in its own editor. */
    saved: () => {
      setEdit(null);
      void reread();
      setSaid("Memory updated.");
    },
    save: () =>
      change(async () => {
        if (!edit || !edit.text.trim()) return;
        await sources.editMemory(edit.point.id, edit.text.trim());
        setEdit(null);
        setSaid("Memory updated.");
      }),
    remove: (point: MemoryPoint) =>
      change(async () => {
        const undo = await sources.removeMemory(point.id);
        setGone((all) => [...all, { point, undo }]);
        setSaid("Removed. Undo puts it back.");
        if (edit?.point.id === point.id) setEdit(null);
      }),
    undo: (removed: Removed) =>
      change(async () => {
        await sources.restoreMemory(removed.undo);
        setGone((all) => all.filter((g) => g !== removed));
        setSaid("Memory restored.");
      }),
    /** Keeps a new line; true once Atlas has it. */
    remember: async (where: "you" | "remembered", text: string) => {
      let kept = false;
      await change(async () => {
        await sources.addLine(where === "you" ? "about" : "business", text);
        kept = true;
        setSaid("Remembered.");
      });
      return kept;
    },
  };
}
