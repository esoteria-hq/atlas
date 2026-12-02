// A fake of the user's people behind the sources, for pages that read the people list as view
// models (the records with what Atlas reads into them: open deals, next steps, evidence), and the
// reminders the user sets on someone (by email; they come with proactivity, `reminderSources`).
// The Rolodex's pages are the fake engine's (fake-rolodex-pages.ts). Every change is recorded.
import type { Person } from "../../src/renderer/api/people";
import type { PersonReminder } from "../../src/renderer/api/person";
import type { AtlasSources } from "../../src/renderer/api/sources";

export class FakePeople {
  /** Every call that changed something, in order. */
  readonly calls: string[] = [];
  reminders: PersonReminder[] = [];

  constructor(public people: Person[]) {}

  get sources(): Partial<AtlasSources> {
    return {
      people: async () => ({ people: [...this.people], reading: null }),
      ...this.reminderSources,
    };
  }

  /** The reminders the rep sets on someone, by their address. */
  get reminderSources(): Partial<AtlasSources> {
    return {
      reminders: async (email) => this.reminders.filter((r) => r.email === email),
      setReminder: async (ask) => {
        this.calls.push(
          `remind ${ask.email} ${"text" in ask ? ask.text : `${ask.day} ${ask.what}`}`,
        );
        const day = "day" in ask ? ask.day : "2026-10-12";
        const what = "what" in ask ? ask.what : "Call Dana";
        const reminder = {
          id: `r${this.reminders.length + 1}`,
          email: ask.email,
          day,
          at: `${day}T07:00:00`,
          what,
        };
        this.reminders = [...this.reminders, reminder];
        return { reminder, existed: false };
      },
      cancelReminder: async (id) => {
        this.calls.push(`cancel reminder ${id}`);
        this.reminders = this.reminders.filter((r) => r.id !== id);
      },
    };
  }
}
