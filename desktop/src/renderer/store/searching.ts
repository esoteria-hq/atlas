// Whether Search or ask is open, so a menu that was open under it is put away
// (app/shell/RailMenus.tsx).
import { type Dispatch, type SetStateAction, useEffect, useState } from "react";
import { atom } from "nanostores";

export const $searching = atom(false);

/** The shell's own say over it. */
export function useSearching(): [boolean, Dispatch<SetStateAction<boolean>>] {
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    $searching.set(searching);
    return () => $searching.set(false);
  }, [searching]);
  return [searching, setSearching];
}
