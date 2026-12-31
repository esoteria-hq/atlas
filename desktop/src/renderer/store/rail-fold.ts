// The rail's fold (old Atlas apps/desktop/src/renderer/paper/shell/rail-mini.ts):
// it folds to icons on the user's press, and on its own at 1000px and below. The user's
// press is remembered per width, so the fold never fights a choice they made at that width. Under
// 760px (as the styles' `max-[760px]`) the rail is a menu, which always shows its words. Per-viewer
// conveniences, kept in localStorage; the one owner of their keys (stored-values.json).
import { useEffect, useState } from "react";
import { holdKept, keep, readKept } from "./kept";

const WIDE_KEY = "atlas.rail.folded";
const NARROW_KEY = "atlas.rail.folded.narrow";
const WIDTH_KEY = "atlas.rail.width";
const NARROW_QUERY = "(min-width: 760px) and (max-width: 1000px)";
const ROOMY_QUERY = "(min-width: 760px)";

/** `untold`: what is said where the window can't be asked. */
function useMedia(query: string, untold = false): boolean {
  const matches = () => (typeof matchMedia === "function" ? matchMedia(query).matches : untold);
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

function currentViewportWidth(): number | undefined {
  return typeof window !== "undefined" && window.innerWidth > 0 ? window.innerWidth : undefined;
}

function useViewportWidth(): number | undefined {
  const [width, setWidth] = useState(currentViewportWidth);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const onResize = () => setWidth(currentViewportWidth());
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return width;
}

export const RAIL_WIDTH = 232;
export const RAIL_MIN_WIDTH = 180;
export const RAIL_MAX_WIDTH = 420;
export const RAIL_MAIN_MIN = 480;
export const RAIL_FOLDED_WIDTH = 64;

export function maxRailWidth(viewportWidth?: number): number {
  if (viewportWidth === undefined || !Number.isFinite(viewportWidth) || viewportWidth <= 0) {
    return RAIL_MAX_WIDTH;
  }
  return Math.max(
    RAIL_MIN_WIDTH,
    Math.min(RAIL_MAX_WIDTH, Math.floor(viewportWidth - RAIL_MAIN_MIN)),
  );
}

export function clampRailWidth(width: number, viewportWidth?: number): number {
  const max = maxRailWidth(viewportWidth);
  if (!Number.isFinite(width)) return clampRailWidth(RAIL_WIDTH, viewportWidth);
  return Math.round(Math.max(RAIL_MIN_WIDTH, Math.min(width, max)));
}

function parseStoredWidth(raw: string | null): number | null {
  if (raw === null || raw.trim() === "") return null;
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : null;
}

export interface RailFold {
  folded: boolean;
  /** The window is narrow enough that the rail is a menu over the page. */
  menu: boolean;
  /** Effective expanded rail width in pixels, clamped to the current viewport. */
  expandedWidth: number;
  /** Maximum expanded rail width in pixels for the current viewport. */
  maxWidth: number;
  toggle(): void;
  setWidth(width: number): void;
  resetWidth(): void;
}

export function useRailFold(): RailFold {
  const narrow = useMedia(NARROW_QUERY);
  const menu = !useMedia(ROOMY_QUERY, true);
  const viewportWidth = useViewportWidth();
  const [picks, setPicks] = useState(() => ({
    wide: readKept(WIDE_KEY),
    narrow: readKept(NARROW_KEY),
  }));
  const [storedWidth, setStoredWidth] = useState<number | null>(() =>
    parseStoredWidth(readKept(WIDTH_KEY)),
  );
  const folded = !menu && (narrow ? picks.narrow !== "0" : picks.wide === "1");
  const maxWidth = maxRailWidth(viewportWidth);
  const expandedWidth = clampRailWidth(storedWidth ?? RAIL_WIDTH, viewportWidth);
  const toggle = () => {
    const next = folded ? "0" : "1";
    keep(narrow ? NARROW_KEY : WIDE_KEY, next);
    setPicks((current) => (narrow ? { ...current, narrow: next } : { ...current, wide: next }));
  };
  const setWidth = (next: number) => {
    const clamped = clampRailWidth(next, viewportWidth);
    keep(WIDTH_KEY, String(clamped));
    setStoredWidth(clamped);
  };
  const resetWidth = () => {
    keep(WIDTH_KEY, null);
    setStoredWidth(null);
  };
  return { folded, menu, expandedWidth, maxWidth, toggle, setWidth, resetWidth };
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdRailFold = () => holdKept([WIDE_KEY, NARROW_KEY, WIDTH_KEY]);
