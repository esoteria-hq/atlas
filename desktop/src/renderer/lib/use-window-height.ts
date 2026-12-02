// How tall the window is, for the few places whose fold depends on it (N4, Akash 2026-11-10: under
// 840 px tall Home's stopping section is a 44 px row; FIX-SPEC-R5 R10). Followed live through the
// media query's change event, so resizing the window takes effect at once.
import { useSyncExternalStore } from "react";

/** Subscribes `changed` to a media query; returns the unsubscribe. */
function watch(query: string, changed: () => void): () => void {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const list = window.matchMedia(query);
  list.addEventListener?.("change", changed);
  return () => list.removeEventListener?.("change", changed);
}

const matches = (query: string): boolean =>
  typeof window.matchMedia === "function" && window.matchMedia(query).matches;

/** Whether the window is under `px` tall, re-rendering the caller when that changes. */
export function useShorterThan(px: number): boolean {
  const query = `(max-height: ${px - 1}px)`;
  return useSyncExternalStore(
    (changed) => watch(query, changed),
    () => matches(query),
    () => false,
  );
}

/** A short window: under 840 px tall (N4). */
export const useShortWindow = (): boolean => useShorterThan(840);
