// The chat's box as other parts of the chat page reach it (FIX-SPEC-R6 S32, S33): focus it, and
// put words in it only while it is empty and open, unsent, with an optional line over it saying
// where they came from. Nothing here ever sends: the user reads the words and presses Send.
import { createContext, use } from "react";

export interface BoxHandle {
  /** Focuses the box. */
  focus(): void;
  /** Puts `text` in the box if it is empty and open; true when it did. `from` is the line over
   * it until the words are sent or cleared. A box with words in it keeps them. */
  put(text: string, from?: string): boolean;
}

export interface BoxHandles {
  /** The handle the box gives while it is drawn. */
  attach(handle: BoxHandle): () => void;
  focus(): void;
  put(text: string, from?: string): boolean;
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
  };
}

export const BoxHandlesContext = createContext<BoxHandles | null>(null);
export const useBoxHandles = (): BoxHandles | null => use(BoxHandlesContext);
