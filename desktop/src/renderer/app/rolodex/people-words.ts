// People in the Rolodex's words: days, going cold, due dates, money and names.
import { preciseMoney } from "../../../shared/money";
import { dayKeyIn, inSentence } from "../../lib/time";
import type { Person } from "../../api/people";

const DAY_MS = 86_400_000;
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
export function dayWord(
  day: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): string {
  return inSentence(dayLabel(day, now, zone));
}

export function dueWords(
  day: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): string | null {
  const due = day ? Date.parse(`${day}T12:00:00Z`) : Number.NaN;
  if (!Number.isFinite(due)) return null;
  const days = Math.round((due - Date.parse(`${dayKeyIn(now, zone)}T12:00:00Z`)) / DAY_MS);
  const md = new Date(due).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
  if (days === 0) return "due today";
  if (days === 1) return "due tomorrow";
  return days < 0 ? `overdue since ${md}` : `due ${md}`;
}

/** A deal's amount, never rounded; `amount` is in whole currency units (dollars, not cents). */
export function fmtAmount(amount: number, currency: string | null | undefined): string {
  const code = (currency ?? "USD").trim().toUpperCase() || "USD";
  // Intl throws on a currency code it can't read ("US$"), so such a code prints after the figure.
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
const NAME_TAIL = /^(jr|sr|ii|iii|iv|phd|md|dds|esq|cpa|mba|pmp|cfa|inc|llc|ltd|co|corp|gmbh)\.?$/i;
const capWord = (w: string) =>
  w.replace(/(^|[-'’])(\p{Ll})/gu, (_m, at: string, c: string) => at + c.toUpperCase());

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

function firstName(person: { name: string | null; email: string }): string {
  const name = person.name?.trim() ? displayName(person.name) : "";
  if (!name) return person.email.split("@")[0] ?? person.email;
  const word = name.split(/\s+/)[0] ?? name;
  return /^\p{L}\.$/u.test(word) ? name : word;
}

export const firstNameOf = (name: string) =>
  name.includes("@") ? name : firstName({ name, email: name });

function wordLetters(name: string): string[] {
  return name
    .replace(/\(.*?\)/g, "")
    .trim()
    .split(/\s+/)
    .map((w) => [...w].find((c) => /\p{L}/u.test(c)) ?? "")
    .filter(Boolean);
}

export function initials(name: string): string {
  return wordLetters(name).slice(0, 2).join("").toUpperCase();
}

function firstAndLastInitials(name: string): string {
  const letters = wordLetters(name);
  if (letters.length === 0) return "";
  const first = letters[0] ?? "";
  const last = letters.length > 1 ? (letters.at(-1) ?? "") : "";
  return `${first}${last}`.toUpperCase();
}

/** Initials for the user's own avatar: first letter of first name and first letter of last name,
 * else derived from their email, else "Y" for "You" so the circle is never empty. */
export function accountInitials(name: string | null | undefined, email?: string | null): string {
  const fromName = name ? firstAndLastInitials(name) : "";
  if (fromName) return fromName;
  const local = email?.trim().split("@")[0] ?? "";
  const fromEmail = local ? firstAndLastInitials(local.replace(/[._+-]+/g, " ")) : "";
  return fromEmail || "Y";
}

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

export function andList(words: readonly string[]): string {
  if (words.length <= 1) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}
