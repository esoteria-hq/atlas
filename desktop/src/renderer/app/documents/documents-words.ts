// The Documents page's words and order (old Atlas apps/desktop/src/renderer/views/atlas/
// DocumentsData.ts, HomeFace.ts and page-asks.ts; old Atlas ADR-1858, ADR-1918, ADR-2006): the
// kinds and their words, the tabs, what each list keeps, today on top, Everything by day, and the
// page's day line.
import type { DocKind, DocSummary } from "../../api/documents";
import type { IconName } from "../../components/icon";
import { dayLabelOf } from "../../lib/time";

/** Each kind's words: its name on a list and in the reader, its type on Home's card, the word a
 * page ask uses for it ("Ask about this brief"), and its icon. */
export const KIND: Record<DocKind, { name: string; type: string; word: string; icon: IconName }> = {
  morning: { name: "Morning brief", type: "Morning brief", word: "brief", icon: "sun" },
  document: { name: "From your chats", type: "Document", word: "document", icon: "doc" },
  routine: { name: "Routine report", type: "Routine report", word: "report", icon: "repeat" },
  atlas: { name: "Atlas's own work", type: "Document", word: "document", icon: "doc" },
  pre: { name: "Before the meeting", type: "Meeting brief", word: "brief", icon: "cal" },
  post: { name: "After the meeting", type: "Meeting write-up", word: "write-up", icon: "cal" },
};

/** What one document is called: its kind's name, and a brief that was for no meeting is a
 * Document. */
export const kindName = (doc: Pick<DocSummary, "kind" | "notAMeeting">): string =>
  doc.kind === "pre" && doc.notAMeeting ? "Document" : KIND[doc.kind].name;

/** A card's top line after its icon: its kind, and where it came from. */
export const topLine = (doc: Pick<DocSummary, "kind" | "notAMeeting" | "from">): string =>
  [kindName(doc), doc.from].filter(Boolean).join(" · ");

/** A card's heading: its title, or the day it is for when its title only says its kind again (a
 * morning brief is titled "Morning brief"). */
export function headingOf(doc: Pick<DocSummary, "kind" | "notAMeeting" | "title" | "forDate">) {
  if (doc.title !== KIND[doc.kind].name && doc.title !== kindName(doc)) return doc.title;
  return new Date(`${doc.forDate}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

/** A card's icon: a web page's own, else its kind's (a brief that was no meeting is a Document). */
export const docIcon = (doc: Pick<DocSummary, "kind" | "notAMeeting" | "page">): IconName =>
  doc.page ? "dashboard" : KIND[doc.kind === "pre" && doc.notAMeeting ? "document" : doc.kind].icon;

export type DocTab = "all" | "morning" | "meeting" | "routine" | "document" | "atlas";
type KindTab = Exclude<DocTab, "all">;

export const DOC_TABS: readonly { key: DocTab; label: string }[] = [
  { key: "all", label: "Everything" },
  { key: "morning", label: "Morning briefs" },
  { key: "meeting", label: "Meetings" },
  { key: "routine", label: "Routine reports" },
  { key: "document", label: "From your chats" },
  { key: "atlas", label: "From Atlas" },
];

export const isDocTab = (key: string | undefined): key is DocTab =>
  DOC_TABS.some((tab) => tab.key === key);

/** The tab a document is listed under; a brief that was for no meeting has none, so Everything
 * lists it by its day. */
export function tabOf(doc: Pick<DocSummary, "kind" | "notAMeeting">): KindTab | null {
  if (doc.kind === "pre" && doc.notAMeeting) return null;
  return doc.kind === "pre" || doc.kind === "post" ? "meeting" : doc.kind;
}

export const inTab = (doc: DocSummary, tab: DocTab): boolean => tab === "all" || tabOf(doc) === tab;

/** What each list keeps, said under it: the engine's windows (`.scratch/documents/spec.md`). A
 * document that leaves the list is never deleted. */
export const KEEPS: Record<DocTab, string> = {
  all: "Briefs, routine reports and what Atlas made on its own stay seven days, documents from your chats thirty days, and a meeting's brief and write-up until the day after it. Every meeting stays on your Calendar.",
  morning: "The last seven days.",
  document: "The last thirty days. Each file also stays in its chat.",
  routine: "The last seven days of each routine's reports.",
  atlas: "The last seven days.",
  meeting:
    "Each meeting stays until the day after it. Its brief and write-up stay on your Calendar.",
};

/** When a row happened: a meeting's start, else when Atlas wrote it. */
export const shownAt = (doc: DocSummary): string => doc.startsAt ?? doc.at;

/** The earlier documents under one kind's tab, newest first. */
export function groupOf(docs: readonly DocSummary[], tab: KindTab) {
  const label = DOC_TABS.find((t) => t.key === tab)?.label ?? tab;
  return { label, docs: docs.filter((doc) => tabOf(doc) === tab) };
}

/** Everything by day: one group per day a document is for, newest day first, latest first in each. */
export function dayGroups(docs: readonly DocSummary[], today: string) {
  const byDay = new Map<string, DocSummary[]>();
  for (const doc of docs) byDay.set(doc.forDate, [...(byDay.get(doc.forDate) ?? []), doc]);
  return [...byDay.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([day, list]) => ({
      day,
      label: dayLabelOf(day, today),
      docs: list.sort((a, b) => shownAt(b).localeCompare(shownAt(a))),
    }));
}

export const CANT_READ = "Atlas can't read your documents right now.";

/** Said instead of a count when some of the rep's documents couldn't be read: they are missing, so
 * never "you've read them all". */
export const SOME_UNREAD = "Atlas couldn't read some of your documents just now.";

/** The page's line before Atlas has written anything: nothing to have read. */
export const NONE_YET =
  "Atlas hasn't written you anything yet. Its briefs and write-ups land here.";

/** The page's day line: what landed today and what this week left unread. */
export function todayLine({ today, unread }: { today: number; unread: number }): string {
  const docs = (n: number) => `${n} ${n === 1 ? "document" : "documents"}`;
  // R51: the raise says which are unread, so today's line says only what landed.
  if (today > 0) return `Atlas wrote ${docs(today)} for you today.`;
  return unread > 0
    ? `Nothing new today. ${unread} from this week you haven't read yet.`
    : "Nothing new today, and you've read this week's.";
}

/** What a screen reader hears once when unread documents land while the list is open (the raised
 * look says it to the eye): one by its kind and title, more by their count. */
export function arrivalWords(
  arrived: readonly Pick<DocSummary, "kind" | "notAMeeting" | "title" | "forDate">[],
): string {
  if (arrived.length === 0) return "";
  const [only] = arrived;
  if (arrived.length === 1 && only) return `New, unread: ${kindName(only)}, ${headingOf(only)}`;
  return `${arrived.length} new unread documents`;
}
