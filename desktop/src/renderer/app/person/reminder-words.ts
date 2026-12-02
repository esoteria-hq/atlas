// A reminder in words (old Atlas apps/desktop/src/renderer/views/atlas/PersonReminder.tsx; old
// Atlas ADR-1782): the day and time it surfaces, and words that ask for one.
import type { PersonReminder } from "../../api/person";
import { clockOf } from "../../lib/time";

/** "Mon Sep 28, 7:00 am": the day and the time it surfaces. */
export const reminderWhen = (reminder: Pick<PersonReminder, "day" | "at">) =>
  `${new Date(`${reminder.day}T12:00:00Z`)
    .toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    })
    .replace(",", "")}, ${clockOf(new Date(reminder.at))}`;

/** A thing to do, said as one ("remind me to…", "don't forget to…"), never a fact about the rep
 * ("remember that…" is Memory's). */
export const isReminderAsk = (text: string) =>
  /\b(?:remind me|don'?t (?:let me )?forget)\b|\bremember to\b/i.test(text);
