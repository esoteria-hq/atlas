// When a thing on the board was made or changed, on the user's own clock: "2:30 pm" today,
// "Yesterday", else "Nov 6", with its year in another.
import { clockIn, dateIn, dayKeyIn, daysFrom } from "../../../lib/time";

export function whenSaid(at: number, now: number, zone: string | null | undefined): string {
  const days = daysFrom(at, now, zone);
  if (days >= 0) return clockIn(at, zone);
  if (days === -1) return "Yesterday";
  const sameYear = dayKeyIn(at, zone).slice(0, 4) === dayKeyIn(now, zone).slice(0, 4);
  return dateIn(at, zone, {
    month: "short",
    day: "numeric",
    ...(sameYear ? {} : { year: "numeric" }),
  });
}
