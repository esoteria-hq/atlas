// How often the user speaks to Atlas, counted on this computer (his D-2: counts only, local;
// FIX-SPEC-QUEUE Q2, Q-R1, Q-R2, Q-R14). Every press timing already goes through one door on its
// way to the engine (`Beats.beat`); the count is taken there, so it holds the same events as the
// engine's count (V4) and keeps counting while the engine is out of reach.
//
// Numbers only, by day: never a word the user said, a window's title, an address, an app's name,
// a session id or a time of day. No screen reads the file and nothing sends it anywhere. The user
// reads it himself, in Terminal: `cat ~/.atlas/speech-counts.json`. So it is written for a person:
// two-space indent, newest day first, each day's keys in alphabetical order, one key to a line.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { isFiniteNumber, isRecord, readJson } from "../shared/narrow";
import { atlasHome } from "./atlas-home";

export interface SpeechCounts {
  v: 1;
  /** Local calendar day, YYYY-MM-DD, to that day's counts by key. */
  days: Record<string, Record<string, number>>;
}

export interface TallyOptions {
  path: string;
  dayOf: (atMs: number) => string;
  flushMs: number;
  keepDays: number;
}

export interface Tally {
  tally(kind: string, detail: string, atMs: number): void;
  flush(): void;
}

const FILE = "speech-counts.json";
/** The detail's names a press's beats may keep, each with a short plain value. */
const NAMES = new Set(["where", "look", "follow", "shown", "outcome"]);
const VALUE = /^[a-z0-9_]{1,24}$/;
const STATUS = /^[a-z_]{1,24}$/;
const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** The computer's own calendar day of a moment. */
export function localDay(atMs: number): string {
  const date = new Date(atMs);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** The keys one beat adds; none for a kind that is not a press's or Dictate's. */
export function keysOf(kind: string, detail: string): string[] {
  if (!kind.startsWith("compose.") && !kind.startsWith("dictate.")) return [];
  const keys = [kind];
  if (kind !== "compose.pressed" && kind !== "compose.answered") return keys;
  const tokens = detail.split(/\s+/).filter(Boolean);
  const [first] = tokens;
  if (kind === "compose.answered" && first !== undefined && STATUS.test(first))
    keys.push(`compose.answered status=${first}`);
  for (const token of tokens) {
    const at = token.indexOf("=");
    if (at <= 0) continue;
    const name = token.slice(0, at);
    const value = token.slice(at + 1);
    if (NAMES.has(name) && VALUE.test(value)) keys.push(`${kind} ${name}=${value}`);
  }
  return keys;
}

/** The counts kept in a file; a missing or unreadable file, or anything in it that is not a
 * day's numbers, is no count. */
export function readSpeechCounts(path = join(atlasHome(), FILE)): SpeechCounts {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return { v: 1, days: {} };
  }
  const days: SpeechCounts["days"] = {};
  const kept = isRecord(raw) && isRecord(raw["days"]) ? raw["days"] : {};
  for (const [day, counts] of Object.entries(kept)) {
    if (!DAY.test(day) || !isRecord(counts)) continue;
    const numbers: Record<string, number> = {};
    for (const [key, count] of Object.entries(counts))
      if (isFiniteNumber(count) && count > 0) numbers[key] = Math.floor(count);
    days[day] = numbers;
  }
  return { v: 1, days };
}

const dayNumber = (day: string): number => {
  const match = DAY.exec(day);
  return match
    ? Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) / 86_400_000
    : 0;
};

/** The file's text: newest day first, each day's keys in alphabetical order, the days older than
 * `keepDays` before the newest left out. */
export function speechCountsText(counts: SpeechCounts, keepDays: number): string {
  const order = Object.keys(counts.days).sort().reverse();
  const newest = order[0] === undefined ? 0 : dayNumber(order[0]);
  const days: SpeechCounts["days"] = {};
  for (const day of order) {
    if (newest - dayNumber(day) >= keepDays) continue;
    const sorted: Record<string, number> = {};
    for (const key of Object.keys(counts.days[day] ?? {}).sort())
      sorted[key] = counts.days[day]?.[key] ?? 0;
    days[day] = sorted;
  }
  return `${JSON.stringify({ v: 1, days }, null, 2)}\n`;
}

/** A counter: `tally` adds in memory only, and the counts are written at most once per `flushMs`
 * onto what the file holds, by swapping a whole new file in. Counting never throws. */
export function createTally(options: Partial<TallyOptions> = {}): Tally {
  const dayOf = options.dayOf ?? localDay;
  const flushMs = options.flushMs ?? 1000;
  const keepDays = options.keepDays ?? 400;
  let pending: SpeechCounts["days"] = {};
  let timer: ReturnType<typeof setTimeout> | null = null;

  const flush = (): void => {
    if (timer) clearTimeout(timer);
    timer = null;
    const adding = pending;
    pending = {};
    if (Object.keys(adding).length === 0) return;
    try {
      const path = options.path ?? join(atlasHome(), FILE);
      const counts = readSpeechCounts(path);
      for (const [day, keys] of Object.entries(adding)) {
        const into = (counts.days[day] ??= {});
        for (const [key, count] of Object.entries(keys)) into[key] = (into[key] ?? 0) + count;
      }
      mkdirSync(dirname(path), { recursive: true });
      const next = `${path}.${process.pid}.tmp`;
      writeFileSync(next, speechCountsText(counts, keepDays));
      renameSync(next, path);
    } catch {
      // A count that can't be written is let go: it never stops a press.
    }
  };

  const tally = (kind: string, detail: string, atMs: number): void => {
    try {
      const keys = keysOf(kind, detail);
      if (keys.length === 0) return;
      const day = (pending[dayOf(atMs)] ??= {});
      for (const key of keys) day[key] = (day[key] ?? 0) + 1;
      if (!timer) {
        timer = setTimeout(flush, flushMs);
        timer.unref?.();
      }
    } catch {
      // Counting never throws.
    }
  };

  return { tally, flush };
}

let own: Tally | null = null;

/** This computer's counter, made the first time a beat is counted, into Atlas's home folder. */
export const tallySpeech = (kind: string, detail: string, atMs: number): void => {
  own ??= createTally();
  own.tally(kind, detail, atMs);
};

/** Writes what this computer's counter holds now: the app is quitting, and its timer never holds
 * the app open, so the last second's presses would otherwise go uncounted. */
export const flushSpeech = (): void => own?.flush();
