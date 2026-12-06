// People in the Rolodex's words (old Atlas apps/desktop/src/renderer/lib/rolodex.ts and
// lib/person-words.ts; old Atlas ADR-1834, ADR-1997): days as a page says them, how long quiet is
// going cold, when something is due, money, and a name, first name, initials and company as a
// face says them; shared by the Rolodex, its pages and the pages that name people.
import { preciseMoney } from "../../../shared/money";
import { dayKeyIn, inSentence } from "../../lib/time";
import type { Person } from "../../api/people";

const DAY_MS = 86_400_000;
/** Quiet this many days or more is going cold. */
export const QUIET_DAYS = 12;

/** Days on the user's calendar from `day` (YYYY-MM-DD) to their day at `now`, as the engine counts
 * them: in `zone`, the user's time zone, when given, else on this computer's clock; null for no
 * day. */
export function daysSince(
  day: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): number | null {
  const then = Date.parse(`${(day ?? "").slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(then)) return null;
  const today = Date.parse(`${dayKeyIn(now, zone)}T00:00:00Z`);
  return Math.max(0, (today - then) / DAY_MS);
}

/** A day (YYYY-MM-DD) as the user's calendar says it from their day at `now`, in `zone` when given,
 * else on this computer's clock: "Today", "Yesterday", "Sep 3", "Sep 3 2025"; "" for no day. */
export function dayLabel(
  day: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): string {
  const key = (day ?? "").slice(0, 10);
  const at = Date.parse(`${key}T12:00:00Z`);
  if (Number.isNaN(at)) return "";
  const today = dayKeyIn(now, zone);
  if (key === today) return "Today";
  if (daysSince(key, now, zone) === 1) return "Yesterday";
  const md = new Date(at).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
  return key.slice(0, 4) === today.slice(0, 4) ? md : `${md} ${key.slice(0, 4)}`;
}

/** A day inside a sentence: "today", "yesterday", "Sep 3". */
export function dayWord(
  day: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): string {
  return inSentence(dayLabel(day, now, zone));
}

/** A step's day in words: "due today", "due tomorrow", "overdue since Sep 20", "due Sep 30". */
export function dueWords(day: string | null | undefined, now: number): string | null {
  const due = day ? Date.parse(`${day}T12:00:00`) : Number.NaN;
  if (!Number.isFinite(due)) return null;
  const noon = new Date(now);
  noon.setHours(12, 0, 0, 0);
  const days = Math.round((due - noon.getTime()) / DAY_MS);
  const md = new Date(due).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  if (days === 0) return "due today";
  if (days === 1) return "due tomorrow";
  return days < 0 ? `overdue since ${md}` : `due ${md}`;
}

/** A deal's amount, never rounded (shared/money.ts): "$48,000", "$1,172.50", "€1,200". A deal
 * comes in dollars, not cents; its currency defaults to dollars. */
export function fmtAmount(amount: number, currency: string | null | undefined): string {
  const code = (currency ?? "USD").trim().toUpperCase() || "USD";
  // A code from the data that Intl can't read ("US$", "dollars") prints after the figure, with
  // its cents, rather than breaking the page.
  const cents = Math.round(amount * 100);
  if (/^[A-Z]{3}$/.test(code)) {
    try {
      return preciseMoney(cents, code);
    } catch {
      // A well-formed code Intl doesn't know falls through to the plain form.
    }
  }
  const sign = cents < 0 ? "−" : "";
  const abs = Math.abs(cents);
  const figure = (abs / 100).toLocaleString("en-US", {
    minimumFractionDigits: abs % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  });
  return `${sign}${figure} ${code}`;
}

/** Words that stay lower case in a name typed all in lower case ("maria de la cruz"). */
const PARTICLES = new Set([
  "da",
  "das",
  "de",
  "del",
  "della",
  "der",
  "di",
  "do",
  "dos",
  "du",
  "la",
  "le",
  "van",
  "von",
  "y",
]);
/** What can follow a comma in a name without it being "Last, First". */
const NAME_TAIL = /^(jr|sr|ii|iii|iv|phd|md|dds|esq|cpa|mba|pmp|cfa|inc|llc|ltd|co|corp|gmbh)\.?$/i;
const capWord = (w: string) =>
  w.replace(/(^|[-'’])(\p{Ll})/gu, (_m, at: string, c: string) => at + c.toUpperCase());

/** A name as the page says it: "Last, First" put back in order, and one typed all in lower case
 * (or several words all in capitals) title-cased; a name in mixed case is the person's own. */
function displayName(raw: string): string {
  let name = raw.trim().replace(/\s+/g, " ");
  const lastFirst = /^([^,]+),\s*([^,]+)$/.exec(name);
  const last = lastFirst?.[1]?.trim();
  const first = lastFirst?.[2]?.trim();
  if (last && first && !NAME_TAIL.test(first) && !/[@\d]/.test(name)) name = `${first} ${last}`;
  const lower = name === name.toLowerCase();
  const upper = name === name.toUpperCase() && name.includes(" ");
  if ((lower || upper) && name !== (lower ? name.toUpperCase() : name.toLowerCase())) {
    name = name
      .toLowerCase()
      .split(" ")
      .map((w, i) => (i > 0 && PARTICLES.has(w) ? w : capWord(w)))
      .join(" ");
  }
  return name;
}

export const nameOf = (person: { name: string | null; email: string }) =>
  person.name?.trim() ? displayName(person.name) : person.email;

/** Someone's first name; a first word that is an initial ("M.") keeps the whole name. */
function firstName(person: { name: string | null; email: string }): string {
  const name = person.name?.trim() ? displayName(person.name) : "";
  if (!name) return person.email.split("@")[0] ?? person.email;
  const word = name.split(/\s+/)[0] ?? name;
  return /^\p{L}\.$/u.test(word) ? name : word;
}

/** A first name from a name alone: "Dana Kim" is "Dana"; an address stays as it is written. */
export const firstNameOf = (name: string) =>
  name.includes("@") ? name : firstName({ name, email: name });

/** Two letters for a face: the name's initials. */
export function initials(name: string): string {
  return name
    .replace(/\(.*?\)/g, "")
    .trim()
    .split(/\s+/)
    .map((w) => [...w].find((c) => /\p{L}/u.test(c)) ?? "")
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

/** Mail providers name no company. */
const FREEMAIL = new Set([
  "gmail",
  "googlemail",
  "yahoo",
  "ymail",
  "outlook",
  "hotmail",
  "live",
  "msn",
  "icloud",
  "me",
  "mac",
  "proton",
  "protonmail",
  "pm",
  "aol",
  "gmx",
  "fastmail",
  "hey",
  "zoho",
  "mail",
]);

/** Someone's company as a face says it: the company on record, else their mail's domain; nothing
 * for a mail provider's domain. */
export function companyLine(
  person: Pick<Person, "email" | "company" | "companyDomain">,
): string | null {
  const company = person.company?.trim() || null;
  const address = company ? /^[^\s@]+@([^\s@]+\.[^\s@]+)$/.exec(company) : null;
  if (company && !address) return company;
  const domain = (address?.[1] ?? person.companyDomain ?? person.email.split("@")[1] ?? "")
    .trim()
    .toLowerCase();
  if (!domain.includes(".") || domain.includes("@")) return null;
  return FREEMAIL.has(domain.split(".")[0] ?? "") ? null : domain;
}

/** "A", "A and B", "A, B and C". */
export function andList(words: readonly string[]): string {
  if (words.length <= 1) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}
