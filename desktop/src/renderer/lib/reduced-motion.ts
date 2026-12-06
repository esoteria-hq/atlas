// Whether the user asked the system for less motion, followed live.
import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

export const prefersReducedMotion = (): boolean =>
  typeof window.matchMedia === "function" && window.matchMedia(QUERY).matches;

/** Calls `changed` whenever the setting changes; returns the unsubscribe. */
export function onReducedMotionChange(changed: () => void): () => void {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const query = window.matchMedia(QUERY);
  query.addEventListener?.("change", changed);
  return () => query.removeEventListener?.("change", changed);
}

export const useReducedMotion = (): boolean =>
  useSyncExternalStore(onReducedMotionChange, prefersReducedMotion, () => false);
