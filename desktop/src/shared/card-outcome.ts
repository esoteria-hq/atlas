// When an approval card the user set aside comes back, in words the window and the capsule share.
import type { ApprovalCard, CardOutcome } from "../contract/generated";
import { clockWords } from "./clock-words";
import { olderEngineOutcome } from "./older-engine-outcome";

const DAY_MS = 86_400_000;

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

/** A card set aside with Not now, and when it comes back on the user's clock (`zone`, which the
 * engine's morning follows): "Set aside. Back tomorrow at 8 am." */
export function setAsideWords(untilAt: number, now: number = Date.now(), zone?: string): string {
  return `Set aside. Back ${dayAndClock(untilAt, now, zone)}.`;
}

function dayAndClock(atSeconds: number, now: number, zone?: string): string {
  const at = clockIn(atSeconds * 1000, zone);
  const days = Math.round((at.day - clockIn(now, zone).day) / DAY_MS);
  const day = days <= 0 ? "" : days === 1 ? "tomorrow " : `${at.weekday} `;
  return `${day}at ${clockWords(at.hour, at.minute)}`;
}

/** When a waiting card leaves Needs you if the user does nothing, said only for a real time:
 * "Good until 4 pm: before the 16:00 slot." */
export function endsWords(
  ends: NonNullable<ApprovalCard["ends"]>,
  now: number = Date.now(),
  zone?: string,
): string {
  const until = dayAndClock(ends.at, now, zone).replace(/^at /, "");
  return `Good until ${until}: ${ends.by === "deadline" ? "its deadline" : ends.why}.`;
}

/** What Not now would say before it is pressed: the user's next 8 am, today's before eight. */
export function notNowWords(now: number = Date.now(), zone?: string): string {
  return clockIn(now, zone).hour < 8 ? "Back at 8 am" : "Back tomorrow at 8 am";
}

export function setAsideUntilOf(card: Pick<ApprovalCard, "lifecycle">): number | null {
  return card.lifecycle.status === "pending" || card.lifecycle.status === "failed"
    ? (card.lifecycle.set_aside_until ?? null)
    : null;
}

export const setAside = (card: Pick<ApprovalCard, "lifecycle">, now = Date.now()) => {
  const until = setAsideUntilOf(card);
  return !!until && until * 1000 > now;
};

/** The card's outcome: the engine's, or worked out here for releases predating
 * `ApprovalCard.outcome` (docs/specs/2026-10-10-desktop-updates-and-releases.md). */
export const outcomeOf = (card: ApprovalCard): CardOutcome =>
  card.outcome ?? olderEngineOutcome(card);

export const doing = (card: ApprovalCard): string => outcomeOf(card).yes.under_way;
