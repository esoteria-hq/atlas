// A time of day as the user types it, read the way they mean it, and the "HH:MM" a form keeps.
import { clockWords } from "../../shared/clock-words";

const two = (n: number) => String(n).padStart(2, "0");

/** "9", "9am", "930", "9:30 pm", "14:00", "noon": as "HH:MM", or null when it is no time. With no
 * half of the day said, an end is the first such time after its start (`after`), and any other hour
 * from 1 to 6 is the afternoon's, as people say it of a working day. */
export function timeTyped(words: string, after?: string): string | null {
  const said = words.trim().toLowerCase().replace(/\./g, "");
  if (said === "noon") return "12:00";
  if (said === "midnight") return "00:00";
  const parts = /^(\d{1,2})(?::?(\d{2}))?\s*(a|am|p|pm)?$/.exec(said);
  if (!parts) return null;
  const typed = Number(parts[1]);
  const minute = Number(parts[2] ?? 0);
  const half = parts[3]?.[0];
  if (minute > 59 || typed > 23 || (half && (typed < 1 || typed > 12))) return null;
  let hour = typed;
  if (half) hour = (typed % 12) + (half === "p" ? 12 : 0);
  else if (typed <= 12 && !parts[1]?.startsWith("0")) {
    if (after !== undefined) {
      const from = minutesOf(after);
      const gap = (at: number) => (at * 60 + minute - from + 1440) % 1440 || 1440;
      const other = (typed + 12) % 24;
      hour = gap(typed % 24) <= gap(other) ? typed % 24 : other;
    } else if (typed >= 1 && typed <= 6) hour = typed + 12;
  }
  return `${two(hour)}:${two(minute)}`;
}

export const minutesOf = (time: string): number => {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  return hour * 60 + minute;
};

export const timeAt = (minutes: number): string => {
  const day = ((minutes % 1440) + 1440) % 1440;
  return `${two(Math.floor(day / 60))}:${two(day % 60)}`;
};

/** "9:30 am" for "09:30"; nothing for nothing. */
export const timeSaid = (time: string): string => {
  if (!time) return "";
  const at = minutesOf(time);
  return clockWords(Math.floor(at / 60), at % 60);
};

/** "30 min", "1 hr", "1 hr 30 min". */
export function lengthSaid(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours ? `${hours} hr` : "", rest ? `${rest} min` : ""].filter(Boolean).join(" ");
}
