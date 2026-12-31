// What an app's own names and values read as on a card. An app's action is sent with fields named
// for a program ("full_name", "companyDomain") and values written for one ("2026-10-11"): the
// common ones have words of their own, and any other is its name taken apart.
import { clockWords } from "../../shared/clock-words";

const WORDS: Readonly<Record<string, string>> = {
  domain: "Company site",
  "company domain": "Company site",
  "website url": "Website",
  "full name": "Name",
  "contact name": "Name",
  "company name": "Company",
  organization: "Company",
  "organization name": "Company",
  "email address": "Email",
  "phone number": "Phone",
  "job title": "Title",
  "linkedin url": "LinkedIn",
  "require sign in": "Must sign in",
  "send notification email": "Emails them",
  "send invitation": "Emails them",
  url: "Link",
  "due date": "Due",
  "start date": "Starts",
  "end date": "Ends",
};
const SAID: Readonly<Record<string, string>> = {
  api: "API",
  crm: "CRM",
  id: "ID",
  ids: "IDs",
  linkedin: "LinkedIn",
  sms: "SMS",
  uri: "link",
  url: "link",
};

/** A program's name for a field, as separate small words: "companyDomain" is "company domain". */
const apart = (name: string): string =>
  name
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2")
    .replace(/[-_.\s]+/g, " ")
    .trim()
    .toLowerCase();

export function fieldWords(name: string): string {
  const words = apart(name);
  const known = WORDS[words];
  if (known) return known;
  const said = words
    .split(" ")
    .map((word) => SAID[word] ?? word)
    .join(" ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

/** Whether a field only points at a record inside the app, which tells the user nothing. */
export const pointsInside = (name: string): boolean =>
  /(?:^| )(?:ids?|uuid|guid)$/.test(apart(name));

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** "2026-10-11" as "Oct 11", with its year when it isn't this one's; null for anything else. */
export function dayWords(value: string, now = new Date()): string | null {
  const [, year, month, day] = DAY.exec(value.trim())?.map(Number) ?? [];
  if (!year || !month || !day) return null;
  const at = new Date(year, month - 1, day);
  if (at.getMonth() !== month - 1 || at.getDate() !== day) return null;
  return at.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    ...(year === now.getFullYear() ? {} : { year: "numeric" }),
  });
}

export function valueWords(value: string): string {
  const day = dayWords(value);
  if (day) return day;
  if (/^true$/i.test(value)) return "Yes";
  if (/^false$/i.test(value)) return "No";
  return value;
}

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;
const SENDS =
  /^((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:, ?(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun))*) (\d{1,2}):(\d{2}) ?- ?(\d{1,2}):(\d{2})(?: ([A-Za-z_]+(?:\/[A-Za-z_+\-0-9]+)*))?$/;

function daysWords(named: readonly string[]): string {
  const on = WEEK.map((day) => named.includes(day));
  if (on.every(Boolean)) return "Every day";
  if (on.every((is, at) => is === at < 5)) return "Weekdays";
  if (on.every((is, at) => is === at > 4)) return "Weekends";
  const from = on.indexOf(true);
  const to = on.lastIndexOf(true);
  if (to - from > 1 && on.slice(from, to + 1).every(Boolean)) return `${WEEK[from]} to ${WEEK[to]}`;
  return WEEK.filter((_, at) => on[at]).join(", ");
}

/** When a campaign sends, as its app keeps it ("Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/New_York"):
 * "Weekdays, 9 am to 5 pm", naming the place whose clock it is when that isn't the user's (`zone`).
 * A date it starts or ends on ("From 2026-10-11") is a day; anything else stays as it is. */
export function scheduleWords(line: string, zone?: string | null): string {
  const found = SENDS.exec(line.trim());
  if (!found) {
    const [word = "", date = ""] = line.trim().split(" ");
    const day = dayWords(date);
    return day && line.trim() === `${word} ${date}` ? `${word} ${day}` : line;
  }
  const [, days = "", fromHour, fromMinute, toHour, toMinute, place] = found;
  const clock = (hour?: string, minute?: string) => clockWords(Number(hour) % 24, Number(minute));
  const city = place?.split("/").at(-1)?.replaceAll("_", " ");
  return [
    daysWords(days.split(/, ?/)),
    `${clock(fromHour, fromMinute)} to ${clock(toHour, toMinute)}${
      city && place !== zone ? ` ${city} time` : ""
    }`,
  ].join(", ");
}
