// Where Atlas stands over the page as its sun, by the hour (docs/design.md, "Atlas"): over Home on
// an arc clear of its words, over a page's head beside its title.
import type { Stand } from "../../store/open-sky";

interface Sun {
  /** Where it stands across the page, 0 at the left edge to 1 at the right. */
  readonly x: number;
  /** Its height, 0 on the horizon to 1 at noon; below 0 it is night. */
  readonly up: number;
}

const DAWN = 6;
const DUSK = 19;

/** Where the sun stands at `hour` (0 to 24, minutes as a fraction). */
export function sunAt(hour: number): Sun {
  const through = (hour - DAWN) / (DUSK - DAWN);
  if (through >= 0 && through <= 1)
    return { x: 0.12 + 0.76 * through, up: Math.sin(Math.PI * through) };
  const night = hour > DUSK ? hour - DUSK : hour + 24 - DUSK;
  const past = night / (24 - DUSK + DAWN);
  return { x: 0.88 - 0.76 * past, up: -Math.sin(Math.PI * past) };
}

const SUN_HIGH = 52;
/** A page narrower than this has two things to ask in a row, not three. */
const NARROW = 790;
/** The least between Atlas and the page's sides. */
const EDGE = 52;
/** As low as Atlas goes, of the way down to the page's foot. */
const LOWEST = 0.62;

/** A page shorter than this has Home's small clock, and its asks higher, so that the
 * day's leaves have room under them. */
const SHORT = 760;
/** What the window has over the page it is on. */
export const SHORT_WINDOW = SHORT + 16;

/** Where the sun stands over Home in pixels: up its arc by the hour, clear of the hour itself
 * and of the box and cards under it, and never down at the page's foot, since Atlas is there
 * to be reached. */
export function sunOverHome(
  sun: Sun,
  view: { width: number; horizon: number; words: number },
): { x: number; y: number } {
  const { width, horizon, words } = view;
  const middle = width / 2;
  const climb =
    sun.up < 0
      ? horizon * LOWEST + (SUN_HIGH + 8 - horizon * LOWEST) * -sun.up
      : horizon + (SUN_HIGH - horizon) * sun.up ** 0.72;
  const y = Math.min(climb, horizon * LOWEST);
  const x = middle + (sun.x * 2 - 1) * 1.02 * middle;
  const room = middle - EDGE;
  const past = (from: number, to: number, at: number) =>
    Math.max(0, Math.min(1, (at - from) / (to - from)));
  const cards = (width < NARROW ? 292 : 405) * past(words + 30, words + 100, y);
  const hour = 250 * (1 - past(84, 98, Math.abs(y - words + 12)));
  const need = Math.max(cards, hour);
  const aside = x - middle;
  if (need > room) return { x: Math.max(EDGE, Math.min(width - EDGE, x)), y: SUN_HIGH };
  return {
    x: middle + (aside < 0 ? -1 : 1) * Math.min(room, Math.max(Math.abs(aside), need)),
    y,
  };
}

/** Room kept over the names of Home's stacks. */
const CLEAR = 28;

/** The page Atlas goes over as the sun: how far down its open part ends, and where its words
 * stand, which on Home is where the hour is, once it is drawn. */
export function viewAt(
  stand: Stand,
  width: number,
  height: number,
  clock: number | null,
): { width: number; horizon: number; words: number } {
  const wide = Math.max(1, width / 1_500);
  return {
    width,
    horizon: Math.max(height - (176 * wide + CLEAR), Math.min(height - 166, 460)),
    words: stand === "home" ? (clock ?? height * 0.3) : height * 0.36,
  };
}

/** A page's title and its keys stand above this. */
export const HEAD_WORDS = 142;
/** How big round Atlas is over a page, and the room kept beside them. */
const BESIDE = 19 + 14;
const HEAD_Y = 38;
/** Where the title and the keys leave no room between them, over the keys' own row. */
const HEAD_HIGH_Y = 24;

/** Over a page's head: in the open between its title and its keys, still moving left to right
 * through the day. */
export function sunOverHead(
  sun: Sun,
  { width, title, keys }: { width: number; title: number; keys: number },
): { x: number; y: number } {
  const ends = Math.min(0.7 * width, Math.max(0.24 * width, title + 32));
  const starts = Math.min(width, keys);
  const x = Math.max(
    ends + BESIDE - 24,
    Math.min(starts - BESIDE, Math.max(ends + 0.08 * width, (0.4 + sun.x * 0.16) * width)),
  );
  return { x, y: starts - ends >= 2 * BESIDE - 24 ? HEAD_Y : HEAD_HIGH_Y };
}

/** 0 by day to 1 at night. */
export function nightAt(hour: number): number {
  const past = (from: number, to: number) => Math.max(0, Math.min(1, (hour - from) / (to - from)));
  return hour < 12 ? 1 - past(4.6, 6.2) : past(18.5, 20.4);
}

/** 0 with the sun high to 1 as it rises and sets. */
export const lowAt = (hour: number): number => Math.max(0, 1 - Math.abs(sunAt(hour).up) * 2.1);
