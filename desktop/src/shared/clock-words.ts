// A time of day in the words every screen uses: the toast, the capsule, Calendar and Routines.

/** "8 am", "2:30 pm", "midnight": the hour on a 12-hour clock, with its minutes only when it has
 * some. */
export function clockWords(hour: number, minute: number): string {
  if (hour === 0 && minute === 0) return "midnight";
  const minutes = minute ? `:${String(minute).padStart(2, "0")}` : "";
  return `${hour % 12 || 12}${minutes} ${hour < 12 ? "am" : "pm"}`;
}

export function clockAt(at: number | Date): string {
  const date = new Date(at);
  return clockWords(date.getHours(), date.getMinutes());
}

/** "4 to 4:30 pm", "11:30 am to 12:15 pm": the half of the day said once when both share it. */
export function spanWords(start: number, end: number): string {
  const from = clockAt(start);
  const to = clockAt(end);
  const half = / (?:am|pm)$/.exec(to)?.[0];
  return `${half && from.endsWith(half) ? from.slice(0, -half.length) : from} to ${to}`;
}
