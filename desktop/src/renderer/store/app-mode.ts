// Top-level workspace mode (`work` vs `code`), mirroring Claude Desktop's top-left switcher.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect } from "react";
import type { Section } from "../lib/nav-places";

export type AppMode = "work" | "code";

export const $appMode = atom<AppMode>("work");

export function setAppMode(mode: AppMode): void {
  $appMode.set(mode);
}

function useAppMode(): AppMode {
  return useStore($appMode);
}

/** The workspace a place belongs to: Code's own page is Code, Settings either (it keeps the mode it
 * was opened from, so Code's Skills and Harnesses rows stay in Code), every other place Work. */
export function modeOfSection(section: Section): AppMode | null {
  if (section === "code") return "code";
  if (section === "settings") return null;
  return "work";
}

/** The mode for the window's place, kept in `$appMode` however the user got there (the rail, ⌘K,
 * Back, a card's link) so every reader of the store agrees with the rail. */
export function useAppModeOf(section: Section): AppMode {
  const kept = useAppMode();
  const placed = modeOfSection(section);
  useEffect(() => {
    if (placed) $appMode.set(placed);
  }, [placed]);
  return placed ?? kept;
}
