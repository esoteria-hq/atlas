// What Home's row holds, by its hour: the clock's rule marks it, and the clock pulled to an hour
// lifts what happened then (app/home/HomeClock.tsx, home-leaf.tsx).
import { atom, computed, map } from "nanostores";
import { useEffect } from "react";
import type { Light } from "../lib/lights";

interface DayThing {
  /** When it was, on the user's clock, 0 to 24. */
  readonly hour: number;
  /** When it ends, for a meeting. */
  readonly ends?: number | undefined;
  readonly title: string;
  readonly light: Light | undefined;
}

export const $things = map<Record<string, DayThing | undefined>>({});

/** Whether the clock is being pulled along the day. */
export const $scrubbing = atom(false);

/** The thing the clock is pulled to. */
export const $lifted = atom<string | null>(null);

/** The thing under the hand, or with focus. */
export const $touched = atom<string | null>(null);

/** The thing the clock's rule points at. */
export const $marked = computed([$lifted, $touched], (lifted, touched) => touched ?? lifted);

/** How far from what came in, in hours, the clock still finds it. */
const REACH = 0.75;

/** What the row holds at `hour`: a meeting under way, else the nearest thing that came in. */
export function thingAt(
  hour: number,
  things: Readonly<Record<string, DayThing | undefined>>,
): string | null {
  let best: string | null = null;
  let off = REACH;
  for (const [key, thing] of Object.entries(things)) {
    if (!thing) continue;
    if (thing.ends !== undefined) {
      if (hour >= thing.hour - 0.05 && hour < thing.ends) return key;
      continue;
    }
    const by = Math.abs(thing.hour - hour);
    if (by < off) {
      best = key;
      off = by;
    }
  }
  return best;
}

/** The hour of a moment on the user's clock, its minutes a part of it. */
export function hourOn(at: number | string, zone: string | undefined): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "numeric",
    hourCycle: "h23",
    timeZone: zone,
  }).formatToParts(new Date(at));
  const part = (type: string) => Number(parts.find((one) => one.type === type)?.value ?? 0);
  return part("hour") + part("minute") / 60;
}

/** Puts one thing of the day on the clock while its leaf is drawn; `at` and `ends` in ms. */
export function useOnClock(
  key: string | undefined,
  time: { at: number; ends?: number | undefined; title: string } | undefined,
  light: Light | undefined,
  zone: string | undefined,
): void {
  const at = time?.at;
  const ends = time?.ends;
  const title = time?.title ?? "";
  useEffect(() => {
    if (!key || at === undefined) return;
    const hour = hourOn(at, zone);
    $things.setKey(key, {
      hour,
      ends: ends === undefined ? undefined : hour + (ends - at) / 3_600_000,
      title,
      light,
    });
    return () => $things.setKey(key, undefined);
  }, [key, at, ends, title, light, zone]);
}
