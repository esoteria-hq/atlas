// How tall the window is, for the few places whose fold depends on it.
import { useSyncExternalStore } from "react";

function watch(query: string, changed: () => void): () => void {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const list = window.matchMedia(query);
  list.addEventListener?.("change", changed);
  return () => list.removeEventListener?.("change", changed);
}

const matches = (query: string): boolean =>
  typeof window.matchMedia === "function" && window.matchMedia(query).matches;

export function useShorterThan(px: number): boolean {
  const query = `(max-height: ${px - 1}px)`;
  return useSyncExternalStore(
    (changed) => watch(query, changed),
    () => matches(query),
    () => false,
  );
}

/** A laptop's window: Home keeps what waits to a row, so the page under it stays open. */
export const useShortWindow = (): boolean => useShorterThan(1_000);
