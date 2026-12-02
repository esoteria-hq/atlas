// Which connections' views the user switched off (FIX-SPEC-R6 S35, Manage's `Show its views in
// Atlas`): kept on this computer, by the connection's name, since a view's card names its
// connection only so (views ask 34; needs Vivek: V45 for the id; views ask 38, not yet on the
// list, to keep it in the engine and not fetch the page at all). On by default. Off: no card and no row is drawn for that
// connection's views in any chat, a pane showing one closes, and its frames are let go.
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

/** Switches `server`'s views on or off on this computer. */
export function setViewsShown(server: string, shown: boolean): void {
  const name = nameOf(server);
  const rest = $viewsOff.get().filter((each) => each !== name);
  const next = shown ? rest : [...rest, name];
  $viewsOff.set(next);
  keep(KEY, next.length > 0 ? JSON.stringify(next) : null);
}

export const viewsShown = (off: readonly string[], server: string) => !off.includes(nameOf(server));

/** Whether `server`'s views are drawn. */
export function useViewsShown(server: string): boolean {
  return viewsShown(useStore($viewsOff), server);
}
