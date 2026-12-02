// When sample data happened, dated from the moment it is read (see sample.ts).

/** Days from today to the next `weekday` (0 Sunday … 6 Saturday), never today. */
export const untilNext = (weekday: number) => (weekday - new Date().getDay() + 7) % 7 || 7;

/** Days back from today to the last `weekday` (today counts). */
export const sinceLast = (weekday: number) => -((new Date().getDay() - weekday + 7) % 7);

/** `hour` o'clock (and `minute`) `days` from today, as ISO. */
export function on(days: number, hour: number, minute = 0): string {
  const day = new Date();
  return new Date(
    day.getFullYear(),
    day.getMonth(),
    day.getDate() + days,
    hour,
    minute,
  ).toISOString();
}
