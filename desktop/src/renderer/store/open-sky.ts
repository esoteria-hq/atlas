// How much of the open page Atlas has over the page that is up. An empty new chat asks for all of
// it until the first message goes; the shell reads it (app/shell/Shell.tsx).
import { atom } from "nanostores";
import { useEffect } from "react";

/** Home's, all of it round its clock; all of it with the page's words in the middle (a new chat);
 * or beside a page's title. */
export type Stand = "home" | "middle" | "page";

export const $openSky = atom<Stand | null>(null);

/** Asks for `stand` while `shown`, and gives it back after. */
export function useOpenSky(shown: boolean, stand: Stand): void {
  useEffect(() => {
    if (!shown) return;
    $openSky.set(stand);
    return () => $openSky.set(null);
  }, [shown, stand]);
}
