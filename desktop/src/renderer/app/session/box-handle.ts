// The chat's box as other parts of the chat page reach it; nothing here ever sends.
import { createContext, use } from "react";

export interface BoxHandle {
  focus(): void;
  /** Puts `text` in an empty, open box; true when it did. `from` is the line over it until sent. */
  put(text: string, from?: string): boolean;
}

export interface BoxHandles {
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
