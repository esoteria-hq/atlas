// When sample data happened, dated from the moment it is read (see sample.ts).
import { dayKeyIn, dayStartIn, hourIn } from "../../src/renderer/lib/time";

/** The sample user's time zone, whose clock the pages say their times on. */
export const SAMPLE_ZONE = "America/New_York";

/** `hour` o'clock (and `minute`) `days` from the user's today on their own clock, whatever clock
 * this computer keeps, as ISO. */
export function onTheirClock(days: number, hour: number, minute = 0): string {
  const noon = Date.parse(`${dayKeyIn(Date.now(), SAMPLE_ZONE)}T12:00:00Z`) + days * 86_400_000;
  const midnight = dayStartIn(noon, SAMPLE_ZONE);
  const at = midnight + (hour * 60 + minute) * 60_000;
  // On the days the clocks change, the hour said is the hour kept.
  return new Date(at + (hour - hourIn(at, SAMPLE_ZONE)) * 3_600_000).toISOString();
}
