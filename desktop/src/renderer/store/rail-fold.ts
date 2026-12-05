// The rail's fold: to icons on the user's press, remembered per width, and on its own at 1000px and
// below (ported from old Atlas apps/desktop/src/renderer/paper/shell/rail-mini.ts).
import { useEffect, useState } from "react";
import { keep, readKept } from "./kept";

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
