// Top-level workspace mode (`work` vs `code`), mirroring Claude Desktop's top-left switcher.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";

export type AppMode = "work" | "code";

export const $appMode = atom<AppMode>("work");

export function setAppMode(mode: AppMode): void {
  $appMode.set(mode);
}

export function useAppMode(): AppMode {
  return useStore($appMode);
}
