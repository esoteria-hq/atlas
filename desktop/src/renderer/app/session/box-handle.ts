// The chat's box as other parts of the chat page reach it; nothing here ever sends.
import { useStore } from "@nanostores/react";
import { atom, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";

type DraftEdit = (draft: string) => string | null;
type BoxOffer = { text: string; from?: string } | { edit: DraftEdit };
type BoxRefusal = "draft" | "files";
type StarterHint = { chip: string; because: BoxRefusal };
type BoxDraft = { sessionId: string | null; text: string; files: readonly File[] };

interface BoxHandle {
  draft: BoxDraft;
  focus(): void;
  put(offer: BoxOffer): "placed" | "unavailable" | BoxRefusal;
}

export interface BoxHandles {
  attach(handle: BoxHandle): () => void;
  focus(): void;
  put(text: string, from?: string): boolean;
  tryStarter(chip: string, edit: DraftEdit): void;
  $starterHint: ReadableAtom<StarterHint | null>;
}

export function createBoxHandles(): BoxHandles {
  let current: BoxHandle | null = null;
  let lastDraft: BoxDraft | null = null;
  const $starterHint = atom<StarterHint | null>(null);
  return {
    attach(handle) {
      const { draft } = handle;
      if (
        !lastDraft ||
        lastDraft.sessionId !== draft.sessionId ||
        lastDraft.text !== draft.text ||
        lastDraft.files !== draft.files
      )
        $starterHint.set(null);
      lastDraft = draft;
      current = handle;
      return () => {
        if (current === handle) current = null;
      };
    },
    focus: () => current?.focus(),
    put: (text, from) => current?.put({ text, from }) === "placed",
    tryStarter(chip, edit) {
      const because = current?.put({ edit });
      $starterHint.set(because === "draft" || because === "files" ? { chip, because } : null);
    },
    $starterHint,
  };
}

const $noStarterHint = atom<StarterHint | null>(null);

export function useStarterHint(handles: BoxHandles | null): StarterHint | null {
  return useStore(handles?.$starterHint ?? $noStarterHint);
}

export const BoxHandlesContext = createContext<BoxHandles | null>(null);
export const useBoxHandles = (): BoxHandles | null => use(BoxHandlesContext);
