// Memory in words: the memory files' sections, where a line came from, cites and days.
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

export const SELLING_LABEL: Readonly<Record<string, string>> = SELLING_LABELS;

export const SELLING_MAX = 600;

export const dayWords = (at: string, now: Date) =>
  whenOf(new Date(at), now).replace(/^(today|yesterday) .*$/, "$1");

export const dateWords = (date: string, now: Date) =>
  dayWords(`${date.slice(0, 10)}T12:00:00`, now);

export function dayName(at: string, now: Date): string {
  const day = dayWords(at, now);
  return /^(today|yesterday)$/.test(day) ? day : weekdayDateOf(new Date(at));
}

/** How each kind of source is said: a chat by its title, the user's email by whom it went to and
 * its subject, their Slack message by its channel or whom its DM is with, what they wrote on their
 * computer (a Glance) by the computer the engine names, its app and window, else the user's own
 * word; an engine from before it named the computer said Mac. */
const KIND_WORDS: Record<LineSource["kind"], (source: LineSource) => string> = {
  chat: ({ title }) => (title?.trim() ? `your ask “${title.trim()}”` : "a conversation with you"),
  told: () => "you told Atlas",
  corrected: () => "you corrected it",
  kept: () => "you kept what Atlas heard",
  email: ({ title, to }) =>
    `your email${to?.trim() ? ` to ${to.trim()}` : ""}${title?.trim() ? ` “${title.trim()}”` : ""}`,
  slack: ({ channel, to }) =>
    `your Slack message${channel?.trim() ? ` in ${channel.trim()}` : to?.trim() ? ` to ${to.trim()}` : ""}`,
  glance: ({ channel, title, computer }) =>
    `what you wrote on your ${computer ?? "Mac"}${channel?.trim() ? ` in ${channel.trim()}` : ""}${title?.trim() ? ` “${title.trim()}”` : ""}`,
};

export const sourceWords = (source: LineSource): string => KIND_WORDS[source.kind](source);

/** A line's cite; null when Atlas doesn't know where it came from (never a guess). */
export function citeOf(
  source: LineSource | null | undefined,
  at: string | null | undefined,
  now: Date,
): string | null {
  if (!source) return null;
  const day = at ? dayWords(at, now) : "";
  return `${sourceWords(source)}${day ? `, ${day}` : ""}`;
}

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

function hourOf(at: string, now: Date): string {
  const day = dayName(at, now);
  return day === "today" ? clockOf(new Date(at)) : `${clockOf(new Date(at))} ${day}`;
}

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

export const learnedFrom = (line: LearnedLine) =>
  line.source ? sourceWords(line.source) : (line.reader ?? "a conversation with you");

export function learnedCite(line: LearnedLine, now: Date): string {
  const from = learnedFrom(line);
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

export function heardCite(line: HeardLine, now: Date, computer: DeviceWord): string {
  const from = line.heardFrom ? `heard from ${line.heardFrom}` : "heard";
  return `${from} ${HEARD_IN[line.heardIn](computer)}, ${dayWords(line.at, now)}`;
}

/** Monday 00:00 of this week, local time: where "new this week" starts. */
export function weekStart(now: Date): number {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
  return day.getTime();
}

export type NewLine = LearnedLine & { section: MemorySection };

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

export const lineSaid = (text: string) => text.replace(/[.\s]*$/, ".");

export const sameLine = (a: string, b: string) =>
  a.toLowerCase().replace(/[.\s]+$/, "") === b.toLowerCase().replace(/[.\s]+$/, "");
