// What the Memory overview changes: a memory edited, removed with Undo, or remembered.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  MEMORY_KEY,
  type MemoryPointItem,
  refusalOf,
  refusedInWords,
  vaultSaid,
} from "../../api/memory";
import { useMemoryApi } from "../../api/engine-memory";
import { usePassingStatus } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";

export interface Removed {
  point: MemoryPointItem;
  undo: string;
}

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
  const memoryApi = useMemoryApi();
  const queries = useQueryClient();
  const offline = useOffline();
  const [edit, setEdit] = useState<{ point: MemoryPointItem; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [gone, setGone] = useState<Removed[]>([]);
  const [said, setSaid] = usePassingStatus();
  const reread = () => queries.invalidateQueries({ queryKey: MEMORY_KEY });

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
    open: (point: MemoryPointItem) => {
      setError("");
      setEdit({ point, text: point.raw ?? point.shown });
    },
    setText: (text: string) => setEdit((was) => (was ? { ...was, text } : was)),
    cancel: () => {
      setEdit(null);
      setError("");
    },
    saved: () => {
      setEdit(null);
      void reread();
      setSaid("Memory updated.");
    },
    save: () =>
      change(async () => {
        if (!edit || !edit.text.trim()) return;
        await memoryApi.editMemory(edit.point.id, edit.text.trim());
        setEdit(null);
        setSaid("Memory updated.");
      }),
    remove: (point: MemoryPointItem) =>
      change(async () => {
        const undo = await memoryApi.removeMemory(point.id);
        setGone((all) => [...all, { point, undo }]);
        setSaid("Removed. Undo puts it back.");
        if (edit?.point.id === point.id) setEdit(null);
      }),
    undo: (removed: Removed) =>
      change(async () => {
        await memoryApi.restoreMemory(removed.undo);
        setGone((all) => all.filter((g) => g !== removed));
        setSaid("Memory restored.");
      }),
    remember: async (where: "you" | "remembered", text: string) => {
      let kept = false;
      await change(async () => {
        await memoryApi.addLine(where === "you" ? "about" : "business", text);
        kept = true;
        setSaid("Remembered.");
      });
      return kept;
    },
  };
}
