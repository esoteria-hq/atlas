// When an approval card the rep set aside comes back, in words for the rep: the main window's toast
// and card and the capsule, which decides the card a Compose press drafted, say it alike. A card
// the rep decided leaves (.scratch/card-system/spec.md decision 5).
import type { ApprovalCard } from "../contract/generated";

const DAY_MS = 86_400_000;

/** A moment as the clock in `zone` reads it (this computer's when none is given). */
function clockIn(at: number, zone?: string) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    weekday: "long",
  }).formatToParts(new Date(at));
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((each) => each.type === type)?.value ?? "";
  const number = (type: Intl.DateTimeFormatPartTypes) => Number(part(type));
  return {
    day: Date.UTC(number("year"), number("month") - 1, number("day")),
    hour: number("hour") % 24,
    minute: number("minute"),
    weekday: part("weekday"),
  };
}

/** A card the rep set aside with Not now, and when it comes back on the rep's clock (`zone`, the
 * rep's time zone, which the engine's morning follows): "Set aside. Back at 8am.", "Set aside.
 * Back tomorrow at 8am.", "Set aside. Back Monday at 8am." */
export function setAsideWords(untilAt: number, now: number = Date.now(), zone?: string): string {
  return `Set aside. Back ${dayAndClock(untilAt, now, zone)}.`;
}

/** A moment from `now` on the user's clock: "at 8am", "tomorrow at 8am", "Monday at 8am". */
function dayAndClock(atSeconds: number, now: number, zone?: string): string {
  const at = clockIn(atSeconds * 1000, zone);
  const minutes = at.minute ? `:${String(at.minute).padStart(2, "0")}` : "";
  const clock = `${at.hour % 12 || 12}${minutes}${at.hour < 12 ? "am" : "pm"}`;
  const days = Math.round((at.day - clockIn(now, zone).day) / DAY_MS);
  const day = days <= 0 ? "" : days === 1 ? "tomorrow " : `${at.weekday} `;
  return `${day}at ${clock}`;
}

/** When a waiting card leaves Needs you if the user does nothing, said only for a real time (V62),
 * as Grok Bot's offer says "Price good for …": "Good until 4pm: before the 16:00 slot.", "Good
 * until tomorrow at 5pm: its deadline." */
export function endsWords(
  ends: NonNullable<ApprovalCard["ends"]>,
  now: number = Date.now(),
  zone?: string,
): string {
  const until = dayAndClock(ends.at, now, zone).replace(/^at /, "");
  return `Good until ${until}: ${ends.by === "deadline" ? "its deadline" : ends.why}.`;
}

/** What Not now would say before it is pressed: the rep's next 8am, today's before eight. */
export function notNowWords(now: number = Date.now(), zone?: string): string {
  return clockIn(now, zone).hour < 8 ? "Back at 8am" : "Back tomorrow at 8am";
}

/** Whether the waiting card is set aside now. */
export const setAside = (card: Pick<ApprovalCard, "set_aside_until">, now = Date.now()) =>
  !!card.set_aside_until && card.set_aside_until * 1000 > now;
