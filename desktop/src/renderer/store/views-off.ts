// Which connections' views the user switched off, kept on this computer by the connection's name.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { keep, readKept } from "./kept";

const KEY = "atlas.views-off";

const read = (): readonly string[] => {
  try {
    const parsed: unknown = JSON.parse(readKept(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((each) => typeof each === "string") : [];
  } catch {
    return [];
  }
};

const nameOf = (server: string) => server.trim().toLowerCase();

export const $viewsOff = atom<readonly string[]>(read());

export function setViewsShown(server: string, shown: boolean): void {
  const name = nameOf(server);
  const rest = $viewsOff.get().filter((each) => each !== name);
  const next = shown ? rest : [...rest, name];
  $viewsOff.set(next);
  keep(KEY, next.length > 0 ? JSON.stringify(next) : null);
}

export const viewsShown = (off: readonly string[], server: string) => !off.includes(nameOf(server));

export function useViewsShown(server: string): boolean {
  return viewsShown(useStore($viewsOff), server);
}
