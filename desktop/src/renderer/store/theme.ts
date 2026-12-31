// Appearance theme (System, Light, Dark, Obsidian): owned by localStorage key
// "atlas.appearance.theme", with the dark one last worn in "atlas.appearance.dark"
// (stored-values.json), synced to :root[data-theme] and
// :root[data-theme-variant], and reactive via nanostores.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { holdKept, keep, readKept } from "./kept";

export type ThemeChoice = "system" | "light" | "dark" | "obsidian";
type ResolvedAppearance = "light" | "dark" | "obsidian";
export type ResolvedTheme = "light" | "dark";

const THEME_KEY = "atlas.appearance.theme";
const DARK_KEY = "atlas.appearance.dark";
const DARK_QUERY = "(prefers-color-scheme: dark)";

function isThemeChoice(value: string | null): value is ThemeChoice {
  return value === "system" || value === "light" || value === "dark" || value === "obsidian";
}

function systemPrefersDark(): boolean {
  return typeof matchMedia === "function" && matchMedia(DARK_QUERY).matches;
}

function resolveAppearance(choice: ThemeChoice): ResolvedAppearance {
  if (choice === "system") return systemPrefersDark() ? "dark" : "light";
  return choice;
}

function themePolarity(appearance: ResolvedAppearance): ResolvedTheme {
  return appearance === "light" ? "light" : "dark";
}

function readInitialChoice(): ThemeChoice {
  const saved = readKept(THEME_KEY);
  return isThemeChoice(saved) ? saved : "light";
}

export const $themeChoice = atom<ThemeChoice>(readInitialChoice());
export const $resolvedTheme = atom<ResolvedTheme>(
  themePolarity(resolveAppearance($themeChoice.get())),
);

let listening = false;

function writeToDom(appearance: ResolvedAppearance): void {
  if (typeof document === "undefined") return;
  const { dataset } = document.documentElement;
  dataset.theme = themePolarity(appearance);
  if (appearance === "obsidian") dataset.themeVariant = "obsidian";
  else delete dataset.themeVariant;
}

function syncFromCurrent(): void {
  const appearance = resolveAppearance($themeChoice.get());
  $resolvedTheme.set(themePolarity(appearance));
  writeToDom(appearance);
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
  if (choice === "dark" || choice === "obsidian")
    keep(DARK_KEY, choice === "obsidian" ? choice : null);
  $themeChoice.set(choice);
  syncFromCurrent();
}

/** Light or dark, where that is all that is asked: dark is the one last worn, and what already
 * looks
 * so, System among them, is left as it is. */
export function wear(look: ResolvedTheme): void {
  if ($resolvedTheme.get() === look) return;
  if (look === "light") setTheme("light");
  else setTheme(readKept(DARK_KEY) === "obsidian" ? "obsidian" : "dark");
}

/** Hold the computer's appearance theme across Sign out's storage clear. */
export const holdTheme = () => holdKept([THEME_KEY, DARK_KEY]);

export function useTheme(): {
  choice: ThemeChoice;
  resolved: ResolvedTheme;
  setTheme: (choice: ThemeChoice) => void;
} {
  const choice = useStore($themeChoice);
  const resolved = useStore($resolvedTheme);
  return { choice, resolved, setTheme };
}
