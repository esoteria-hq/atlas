// Whether the window is wide enough for two things to be read side by side.
import { useSyncExternalStore } from "react";

const listOf = (px: number) =>
  typeof window.matchMedia === "function" ? window.matchMedia(`(min-width: ${px}px)`) : null;

export function useWindowFrom(px: number): boolean {
  return useSyncExternalStore(
    (changed) => {
      const list = listOf(px);
      list?.addEventListener?.("change", changed);
      return () => list?.removeEventListener?.("change", changed);
    },
    () => !!listOf(px)?.matches,
    () => false,
  );
}

/** Whether the window is narrower than `px`; false where that can't be told. */
export function useNarrowerThan(px: number): boolean {
  const from = useWindowFrom(px);
  return typeof window.matchMedia === "function" && !from;
}
