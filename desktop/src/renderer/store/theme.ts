// Appearance theme (System, Light, Dark): owned by localStorage key "atlas.appearance.theme"
// (stored-values.json), synced to :root[data-theme] and reactive via nanostores.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { holdKept, keep, readKept } from "./kept";

export type ThemeChoice = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

const THEME_KEY = "atlas.appearance.theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";

function isThemeChoice(value: string | null): value is ThemeChoice {
  return value === "system" || value === "light" || value === "dark";
}

function systemPrefersDark(): boolean {
  return typeof matchMedia === "function" && matchMedia(DARK_QUERY).matches;
}

function resolveTheme(choice: ThemeChoice): ResolvedTheme {
  if (choice === "light" || choice === "dark") return choice;
  return systemPrefersDark() ? "dark" : "light";
}

function readInitialChoice(): ThemeChoice {
  const saved = readKept(THEME_KEY);
  return isThemeChoice(saved) ? saved : "system";
}

export const $themeChoice = atom<ThemeChoice>(readInitialChoice());
export const $resolvedTheme = atom<ResolvedTheme>(resolveTheme($themeChoice.get()));

let listening = false;

function writeToDom(resolved: ResolvedTheme): void {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.theme = resolved;
  }
}

function syncFromCurrent(): void {
  const resolved = resolveTheme($themeChoice.get());
  $resolvedTheme.set(resolved);
  writeToDom(resolved);
}

/** Apply the persisted theme immediately before React mounts and watch OS dark-mode changes. */
export function initTheme(): void {
  const saved = readInitialChoice();
  $themeChoice.set(saved);
  syncFromCurrent();
  if (!listening && typeof matchMedia === "function") {
    listening = true;
    const media = matchMedia(DARK_QUERY);
    media.addEventListener("change", () => {
      if ($themeChoice.get() === "system") syncFromCurrent();
    });
  }
}

/** Persist and immediately apply the user's chosen appearance theme. */
export function setTheme(choice: ThemeChoice): void {
  keep(THEME_KEY, choice);
  $themeChoice.set(choice);
  syncFromCurrent();
}

/** Hold the computer's appearance theme across Sign out's storage clear. */
export const holdTheme = () => holdKept([THEME_KEY]);

export function useTheme(): {
  choice: ThemeChoice;
  resolved: ResolvedTheme;
  setTheme: (choice: ThemeChoice) => void;
} {
  const choice = useStore($themeChoice);
  const resolved = useStore($resolvedTheme);
  return { choice, resolved, setTheme };
}
