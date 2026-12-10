// Appearance theme (System, Light, Dark, Obsidian): owned by localStorage key
// "atlas.appearance.theme" (stored-values.json), synced to :root[data-theme] and
// :root[data-theme-variant], and reactive via nanostores.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { holdKept, keep, readKept } from "./kept";

export type ThemeChoice = "system" | "light" | "dark" | "obsidian";
export type ResolvedAppearance = "light" | "dark" | "obsidian";
export type ResolvedTheme = "light" | "dark";

const THEME_KEY = "atlas.appearance.theme";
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
export const $resolvedAppearance = atom<ResolvedAppearance>(resolveAppearance($themeChoice.get()));
export const $resolvedTheme = atom<ResolvedTheme>(themePolarity($resolvedAppearance.get()));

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
  $resolvedAppearance.set(appearance);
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
  $themeChoice.set(choice);
  syncFromCurrent();
}

/** Hold the computer's appearance theme across Sign out's storage clear. */
export const holdTheme = () => holdKept([THEME_KEY]);

export function useTheme(): {
  choice: ThemeChoice;
  resolved: ResolvedTheme;
  appearance: ResolvedAppearance;
  setTheme: (choice: ThemeChoice) => void;
} {
  const choice = useStore($themeChoice);
  const resolved = useStore($resolvedTheme);
  const appearance = useStore($resolvedAppearance);
  return { choice, resolved, appearance, setTheme };
}
