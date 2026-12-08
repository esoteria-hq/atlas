// The rail's fold (old Atlas apps/desktop/src/renderer/paper/shell/rail-mini.ts):
// it folds to icons on the user's press, and on its own at 1000px and below. The user's
// press is remembered per width, so the fold never fights a choice they made at that width. At
// 760px and below the rail is a menu, which always shows its words. The work areas under the Work
// row fold away by its chevron. Per-viewer conveniences, kept in localStorage; the one owner of
// their keys (stored-values.json).
import { useEffect, useState } from "react";
import { holdKept, keep, readKept } from "./kept";

const WIDE_KEY = "atlas.rail.folded";
const NARROW_KEY = "atlas.rail.folded.narrow";
const NARROW_QUERY = "(min-width: 761px) and (max-width: 1000px)";
const MENU_QUERY = "(max-width: 760px)";

function useMedia(query: string): boolean {
  const matches = () => typeof matchMedia === "function" && matchMedia(query).matches;
  const [now, setNow] = useState(matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const media = matchMedia(query);
    const onChange = () => setNow(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [query]);
  return now;
}

export const RAIL_WIDTH = 232;
export const RAIL_FOLDED_WIDTH = 64;

export interface RailFold {
  folded: boolean;
  /** The window is narrow enough that the rail is a menu over the page. */
  menu: boolean;
  toggle(): void;
}

export function useRailFold(): RailFold {
  const narrow = useMedia(NARROW_QUERY);
  const menu = useMedia(MENU_QUERY);
  const [picks, setPicks] = useState(() => ({
    wide: readKept(WIDE_KEY),
    narrow: readKept(NARROW_KEY),
  }));
  const folded = !menu && (narrow ? picks.narrow !== "0" : picks.wide === "1");
  const toggle = () => {
    const next = folded ? "0" : "1";
    keep(narrow ? NARROW_KEY : WIDE_KEY, next);
    setPicks((current) => (narrow ? { ...current, narrow: next } : { ...current, wide: next }));
  };
  return { folded, menu, toggle };
}

const WORK_AREAS_KEY = "atlas.rail.workAreas";

/** The work areas under the rail's Work row: shown until the user hides them with its chevron,
 * and kept as they left them. */
export function useWorkAreasShown(): { shown: boolean; toggle(): void } {
  const [shown, setShown] = useState(() => readKept(WORK_AREAS_KEY) !== "0");
  const toggle = () => {
    keep(WORK_AREAS_KEY, shown ? "0" : null);
    setShown(!shown);
  };
  return { shown, toggle };
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdRailFold = () => holdKept([WIDE_KEY, NARROW_KEY, WORK_AREAS_KEY]);
