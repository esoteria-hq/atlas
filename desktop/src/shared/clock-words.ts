// A time of day in the words every screen uses: the toast, the capsule, Calendar and Routines.

/** "8 am", "2:30 pm", "midnight": the hour on a 12-hour clock, with its minutes only when it has
 * some. */
export function clockWords(hour: number, minute: number): string {
  if (hour === 0 && minute === 0) return "midnight";
  const minutes = minute ? `:${String(minute).padStart(2, "0")}` : "";
  return `${hour % 12 || 12}${minutes} ${hour < 12 ? "am" : "pm"}`;
}

/** A moment on this computer's clock, in the same words. */
export function clockAt(at: number | Date): string {
  const date = new Date(at);
  return clockWords(date.getHours(), date.getMinutes());
}
