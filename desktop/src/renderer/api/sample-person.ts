// Sample reminders on people for development (see sample.ts), which last until a reload: they come
// with proactivity. The records and every change on them are the engine's (person.*, label.*).
import type { PersonReminder, ReminderAsk } from "./person";

const dayOf = (days: number) => {
  const day = new Date(Date.now() + days * 86_400_000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
};

let reminders: PersonReminder[] = [];

export const sampleReminders = async (email: string) => reminders.filter((r) => r.email === email);
export async function sampleSetReminder(ask: ReminderAsk) {
  const day = "day" in ask ? ask.day : dayOf(1);
  const what = "what" in ask ? ask.what : ask.text.replace(/^remind me to\s*/i, "");
  const reminder = {
    id: `r${reminders.length + 1}`,
    email: ask.email,
    day,
    at: `${day}T07:00:00`,
    what,
  };
  reminders = [...reminders, reminder];
  return { reminder, existed: false };
}
export async function sampleCancelReminder(id: string) {
  reminders = reminders.filter((r) => r.id !== id);
}
