// The chat's box as other parts of the chat page reach it; nothing here ever sends.
import { createContext, use } from "react";

export interface BoxHandle {
  focus(): void;
  /** Puts `text` in an empty, open box; true when it did. `from` is the line over it until sent. */
  put(text: string, from?: string): boolean;
  /** Sends `text` as it is, from an empty, open box: for a key that says all of it. */
  ask(text: string): boolean;
  /** Stages a marked-up image file and appends optional pin instructions to the open composer. */
  stageMarkup(file: File, prompt?: string): boolean;
}

export interface BoxHandles {
  attach(handle: BoxHandle): () => void;
  focus(): void;
  put(text: string, from?: string): boolean;
  /** Sends `text` as it is, from an empty, open box: for a key that says all of it. */
  ask(text: string): boolean;
  stageMarkup(file: File, prompt?: string): boolean;
}

export function createBoxHandles(): BoxHandles {
  let current: BoxHandle | null = null;
  return {
    attach(handle) {
      current = handle;
      return () => {
        if (current === handle) current = null;
      };
    },
    focus: () => current?.focus(),
    put: (text, from) => current?.put(text, from) ?? false,
    ask: (text) => current?.ask(text) ?? false,
    stageMarkup: (file, prompt) => current?.stageMarkup(file, prompt) ?? false,
  };
}

export const BoxHandlesContext = createContext<BoxHandles | null>(null);
export const useBoxHandles = (): BoxHandles | null => use(BoxHandlesContext);
