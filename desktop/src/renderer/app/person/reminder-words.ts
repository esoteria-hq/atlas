// A reminder in words: the day and time it surfaces, and words that ask for one.
import type { PersonReminder } from "../../api/person";
import { clockIn, type Zone } from "../../lib/day-clock";

export const reminderWhen = (reminder: Pick<PersonReminder, "day" | "at">, zone?: Zone) =>
  `${new Date(`${reminder.day}T12:00:00Z`)
    .toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    })
    .replace(",", "")}, ${clockIn(new Date(reminder.at), zone)}`;

/** A thing to do, asked as one ("remind me to…"), never a fact about the user ("remember that…"
 * is Memory's). */
export const isReminderAsk = (text: string) =>
  /\b(?:remind me|don'?t (?:let me )?forget)\b|\bremember to\b/i.test(text);
