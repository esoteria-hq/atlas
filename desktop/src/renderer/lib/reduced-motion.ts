// Whether the rep asked the system for less motion: the capsule's orb then holds one frame, an
// answer arrives whole, and the lit card is brought into view without a scroll's animation.
// Followed live: turning Reduce Motion on or off while Atlas is open takes effect at once (Apple
// HIG audit 6a, 2026-10-14).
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

/** The setting, re-rendering the caller when it changes. */
export const useReducedMotion = (): boolean =>
  useSyncExternalStore(onReducedMotionChange, prefersReducedMotion, () => false);
