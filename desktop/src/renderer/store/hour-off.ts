// How far the hour on Home's clock stands from this computer's own, in hours: the user's zone, and
// while they pull the clock along the day, how far they have pulled it. Atlas crosses the page by
// the hour the clock shows (components/orb/SunWay.tsx).
import { atom } from "nanostores";
import { useEffect } from "react";

export const $hourOff = atom(0);

/** The user's zone alone, for when Home gives the hour back. */
let zone = 0;

/** Has Atlas go by the clock: `now` is the hour it says, `pulled` how far the user has pulled
 * it. Leaving Home gives the hour back, however far it was pulled. */
export function useClockHour(now: number, pulled: number): void {
  useEffect(() => {
    const here = new Date();
    const apart = now - (here.getHours() + here.getMinutes() / 60);
    // Within a few minutes it is this computer's own clock, a tick behind.
    zone = Math.abs(apart) < 0.1 ? 0 : ((apart + 36) % 24) - 12;
    $hourOff.set(zone + pulled);
  }, [now, pulled]);
  useEffect(() => () => $hourOff.set(zone), []);
}

/** Has Atlas go by the user's own zone on every page, before Home has said the hour. */
export function useZoneHour(name: string | undefined): void {
  useEffect(() => {
    if (!name) return;
    const now = new Date();
    const there = new Intl.DateTimeFormat("en-US", {
      hour: "numeric",
      minute: "numeric",
      hourCycle: "h23",
      timeZone: name,
    }).formatToParts(now);
    const part = (type: string) => Number(there.find((one) => one.type === type)?.value ?? 0);
    const apart = part("hour") + part("minute") / 60 - (now.getHours() + now.getMinutes() / 60);
    zone = Math.abs(apart) < 0.1 ? 0 : ((apart + 36) % 24) - 12;
    $hourOff.set(zone);
  }, [name]);
}

/** The hour on Home's clock, 0 up to 24. */
export function hourNow(): number {
  const now = new Date();
  return (((now.getHours() + now.getMinutes() / 60 + $hourOff.get()) % 24) + 24) % 24;
}
