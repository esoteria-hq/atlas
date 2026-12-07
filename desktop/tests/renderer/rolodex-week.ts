// An example week as the Rolodex's people, on Friday Oct 9 2026 (NOW in people-fixtures).
import type { PersonSeed } from "./fake-rolodex-pages";

/** Unix seconds at `hour` on a day of 2026 (`month` from 0), on this computer's clock. */
export const seconds = (month: number, day: number, hour = 10, minute = 0) =>
  new Date(2026, month, day, hour, minute).getTime() / 1000;

export function row(
  name: string | null,
  email: string,
  fields: Partial<PersonSeed> = {},
): PersonSeed {
  return {
    name,
    email,
    also: [],
    title: null,
    company: null,
    relationship: null,
    colleague: false,
    pitch: false,
    left_out: false,
    labels: [],
    tab: "not_sure_yet",
    last_touch_at: null,
    next_step: null,
    ...fields,
  };
}

export const SAM = row("Sam Rivera", "sam@growthly.co", {
  company: "Growthly",
  tab: "pitches",
  pitch: true,
  last_touch_at: seconds(9, 7, 8, 30),
});

export const ROSA = row("Rosa Lima", "rosa@wingtip.com", {
  company: "Wingtip",
  tab: "not_sure_yet",
  last_touch_at: seconds(9, 8, 16),
});

export const DAN = row("Dan Okafor", "dan@acme.com", {
  company: "Acme",
  tab: "no_reply_yet",
  last_touch_at: seconds(9, 6, 11, 5),
});

export const PRIYA = row("Priya Shah", "priya@acme.com", {
  company: "Acme",
  also: ["priya.shah.example@gmail.com"],
  title: "Head of Procurement",
  tab: "not_sure_yet",
  last_touch_at: seconds(9, 2, 18, 40),
});

export const LEO = row("Leo Park", "leo@acme.com", {
  company: "Acme",
  tab: "no_reply_yet",
  last_touch_at: seconds(9, 1, 9, 12),
});

export const JORDAN = row("Jordan Wells", "jordan@northwind.io", {
  company: "Northwind",
  tab: "colleagues",
  last_touch_at: seconds(8, 30),
});

export const ELENA = row("Elena Novak", "elena@contoso.com", {
  company: "Contoso",
  relationship: "client",
  tab: "clients",
  labels: ["Renewal"],
  last_touch_at: seconds(8, 20),
});

export const TOM = row("Tom Berg", "tom@litware.com", {
  company: "Litware",
  relationship: "client",
  tab: "clients",
  last_touch_at: seconds(5, 15),
});

/** Last in touch first. */
export const WEEK = [SAM, ROSA, DAN, PRIYA, LEO, JORDAN, ELENA, TOM];

export const NINA = row("Nina Patel", "nina@fabrikam.com", {
  company: "Fabrikam",
  tab: null,
  last_touch_at: seconds(7, 25),
});
