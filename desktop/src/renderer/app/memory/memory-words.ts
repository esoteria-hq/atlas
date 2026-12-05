// Memory in words (old Atlas apps/desktop/src/renderer/views/atlas/MemoryData.ts; old Atlas
// ADR-1835, ADR-1942): the memory files' sections in order, How you sell's labels, where a line
// came from, a cite, a day, Facts' last and next upkeep, why a line left it, a learned
// line's cite and where a heard line was heard and from whom, and what is new this week.
import { SELLING_LABELS } from "../../../contract/generated";
import type { DeviceWord } from "../../lib/platform";
import type {
  DroppedLine,
  HeardLine,
  LearnedLine,
  LineSource,
  MemoryFiles,
} from "../../api/memory";
import type { IconName } from "../../components/icon";
import { clockOf, weekdayDateOf, whenOf } from "../../lib/time";
import { cap } from "../../lib/words";

export type MemorySection =
  "you" | "context" | "business" | "sell" | "preferences" | "voice" | "learned" | "archived";

/** The memory files' sections in order (USER.md's About you and Context, MEMORY.md's Facts, How
 * you sell and Preferences, then Your voice): each section's name, where its lines come from, and
 * its mark. */
export const SECTIONS: readonly {
  key: MemorySection;
  name: string;
  from: string;
  icon: IconName;
}[] = [
  { key: "you", name: "About you", from: "From you", icon: "people" },
  {
    key: "context",
    name: "Context",
    from: "What you're working on",
    icon: "book",
  },
  {
    key: "business",
    name: "Facts",
    from: "From your work and life",
    icon: "layers",
  },
  { key: "sell", name: "How you sell", from: "You wrote it", icon: "target" },
  {
    key: "preferences",
    name: "Preferences",
    from: "From you and your asks",
    icon: "chat",
  },
  {
    key: "voice",
    name: "Your voice",
    from: "From your sent mail",
    icon: "mail",
  },
  {
    key: "learned",
    name: "Recently learned",
    from: "Mail, meetings, your asks",
    icon: "spark",
  },
  {
    key: "archived",
    name: "Archived memory",
    from: "Still searchable",
    icon: "book",
  },
];

export const isSection = (key: string | null | undefined): key is MemorySection =>
  SECTIONS.some((s) => s.key === key);

/** How you sell's rows in the user's words: the labels the engine reads them by in MEMORY.md. */
export const SELLING_LABEL: Readonly<Record<string, string>> = SELLING_LABELS;

/** The longest a How you sell answer can be. */
export const SELLING_MAX = 600;

/** A date in a cite: "today", "yesterday", "Sep 18". */
export const dayWords = (at: string, now: Date) =>
  whenOf(new Date(at), now).replace(/^(today|yesterday) .*$/, "$1");

/** A calendar date (YYYY-MM-DD, or an ISO time read only for its date) in a cite: "today", "Sep 18". */
export const dateWords = (date: string, now: Date) =>
  dayWords(`${date.slice(0, 10)}T12:00:00`, now);

/** A day as a header says it: "today", "yesterday", else "Mon Sep 21". */
export function dayName(at: string, now: Date): string {
  const day = dayWords(at, now);
  return /^(today|yesterday)$/.test(day) ? day : weekdayDateOf(new Date(at));
}

/** How each kind of source is said: a chat by its title, the user's email by whom it went to and
 * its subject, their Slack message by its channel or whom its DM is with, what they wrote on their
 * `computer` (a Glance, `deviceWord`) by its app and window, else the user's own word. */
const KIND_WORDS: Record<LineSource["kind"], (source: LineSource, computer: DeviceWord) => string> =
  {
    chat: ({ title }) => (title?.trim() ? `your ask “${title.trim()}”` : "a conversation with you"),
    told: () => "you told Atlas",
    corrected: () => "you corrected it",
    kept: () => "you kept what Atlas heard",
    email: ({ title, to }) =>
      `your email${to?.trim() ? ` to ${to.trim()}` : ""}${title?.trim() ? ` “${title.trim()}”` : ""}`,
    slack: ({ channel, to }) =>
      `your Slack message${channel?.trim() ? ` in ${channel.trim()}` : to?.trim() ? ` to ${to.trim()}` : ""}`,
    glance: ({ channel, title }, computer) =>
      `what you wrote on your ${computer}${channel?.trim() ? ` in ${channel.trim()}` : ""}${title?.trim() ? ` “${title.trim()}”` : ""}`,
  };

/** What a line came from: "your ask “Book Ola”", "you told Atlas", "your email to Priya Shah
 * “Re: Pricing”", "your Slack message in #deals", "what you wrote on your Mac in WhatsApp “Dana
 * Reyes”". */
export const sourceWords = (source: LineSource, computer: DeviceWord): string =>
  KIND_WORDS[source.kind](source, computer);

/** A line's cite: "you told Atlas, Sep 10", "your ask “Territory”, today"; null when Atlas doesn't
 * know where it came from (never a guess). */
export function citeOf(
  source: LineSource | null | undefined,
  at: string | null | undefined,
  now: Date,
  computer: DeviceWord,
): string | null {
  if (!source) return null;
  const day = at ? dayWords(at, now) : "";
  return `${sourceWords(source, computer)}${day ? `, ${day}` : ""}`;
}

/** Facts' header, the hourly memory upkeep's last look and its next: "Rewritten 9:30 am · next
 * 10:30 am", "Rewritten 11:30 pm yesterday". */
export function rewriteWords(
  business: { rewrittenAt: string | null; nextAt: string | null },
  now: Date,
): string {
  const rewritten = business.rewrittenAt;
  if (!rewritten) return "";
  const next =
    business.nextAt && Date.parse(business.nextAt) > now.getTime()
      ? ` · next ${hourOf(business.nextAt, now)}`
      : "";
  return `Rewritten ${hourOf(rewritten, now)}${next}`;
}

/** A time on a header: "9:30 am" today, else with its day ("11:30 pm yesterday"). */
function hourOf(at: string, now: Date): string {
  const day = dayName(at, now);
  return day === "today" ? clockOf(new Date(at)) : `${clockOf(new Date(at))} ${day}`;
}

/** Why a line left Facts, and when. */
export function droppedWhy(dropped: DroppedLine, now: Date): string {
  const on = dayWords(dropped.at, now);
  switch (dropped.why) {
    case "corrected":
      return `you corrected it, ${on}${dropped.toShown ? `; it reads “${dropped.toShown}” now` : ""}`;
    case "forgotten":
      return `you took it off, ${on}`;
    case "updated":
      return `Atlas updated it, ${on}${dropped.toShown ? `; it reads “${dropped.toShown}” now` : ""}`;
    case "removed":
      return `Atlas let it go, ${on}`;
    case "archived":
      return `Atlas moved it to Archived memory to make room, ${on}; search still finds it`;
  }
}

/** Where a learned line came from: its source, else the reader that learned it. */
export const learnedFrom = (line: LearnedLine, computer: DeviceWord) =>
  line.source ? sourceWords(line.source, computer) : (line.reader ?? "a conversation with you");

/** A learned line's cite: "your ask “Territory”, 9:58 am · Today". */
export function learnedCite(line: LearnedLine, now: Date, computer: DeviceWord): string {
  const from = learnedFrom(line, computer);
  if (!line.at) return from;
  return `${from}, ${clockOf(new Date(line.at))} · ${cap(dayName(line.at, now))}`;
}

const HEARD_IN: Record<HeardLine["heardIn"], (computer: DeviceWord) => string> = {
  email: () => "in an email",
  slack: () => "in Slack",
  message: () => "in a message",
  atlas_work: () => "in Atlas's own work",
  mac_files: (computer) => `in your files on this ${computer}`,
};

/** Where a heard line was heard, from whom and when: "heard from Dana in an email, today"; a file
 * on this `computer` (`deviceWord`) names it. */
export function heardCite(line: HeardLine, now: Date, computer: DeviceWord): string {
  const from = line.heardFrom ? `heard from ${line.heardFrom}` : "heard";
  return `${from} ${HEARD_IN[line.heardIn](computer)}, ${dayWords(line.at, now)}`;
}

/** Monday 00:00 of this week: where "new this week" starts. */
export function weekStart(now: Date): number {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
  return day.getTime();
}

/** Something new this week and the section it is in. */
export type NewLine = LearnedLine & { section: MemorySection };

/** What Atlas learned this week, newest first, across every section: Recently learned's lines, and
 * Your voice's when it was learned this week (from the user's sent mail). */
export function thisWeek(files: MemoryFiles | undefined, now: Date): NewLine[] {
  const learned = (files?.learned?.lines ?? []).map((line) => ({
    ...line,
    section: "learned" as const,
  }));
  const voice = files?.voice;
  const learnedAt = voice?.learnedAt;
  const voiced = learnedAt
    ? voice.lines.map((line) => ({
        key: `voice:${line}`,
        text: line,
        shown: line,
        file: null,
        reader: "your sent mail",
        at: learnedAt,
        section: "voice" as const,
      }))
    : [];
  return [...learned, ...voiced]
    .filter((line) => Date.parse(line.at) >= weekStart(now))
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

/** A line as a screen reader hears it: one full stop at its end. */
export const lineSaid = (text: string) => text.replace(/[.\s]*$/, ".");

/** Two lines that say the same thing, whatever their case and end stop. */
export const sameLine = (a: string, b: string) =>
  a.toLowerCase().replace(/[.\s]+$/, "") === b.toLowerCase().replace(/[.\s]+$/, "");
