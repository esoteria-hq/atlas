// The chat's box as other parts of the chat page reach it; nothing here ever sends.
import { createContext, use } from "react";

type BoxOffer = string | ((draft: string) => string | null);

export interface BoxHandle {
  focus(): void;
  /** A line goes in an empty box; a starter can continue a draft, or return null to leave it. */
  put(offer: BoxOffer, from?: string): boolean;
}

export interface BoxHandles {
  attach(handle: BoxHandle): () => void;
  focus(): void;
  put(offer: BoxOffer, from?: string): boolean;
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
