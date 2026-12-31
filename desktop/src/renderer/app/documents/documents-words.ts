// The Documents page's words and order: the kinds, the tabs, what each list keeps and the day line.
import type { DocKind, DocSummary } from "../../api/documents";
import type { IconName } from "../../components/icon";
import { type DayNamed, dayNamed } from "../../lib/shelf-days";

export const KIND: Record<DocKind, { name: string; type: string; word: string; icon: IconName }> = {
  morning: { name: "Morning brief", type: "Morning brief", word: "brief", icon: "sun" },
  document: { name: "From your chats", type: "Document", word: "document", icon: "doc" },
  routine: { name: "Routine report", type: "Routine report", word: "report", icon: "repeat" },
  atlas: { name: "Atlas's own work", type: "Document", word: "document", icon: "doc" },
  pre: { name: "Before the meeting", type: "Meeting brief", word: "brief", icon: "cal" },
  post: { name: "After the meeting", type: "Meeting write-up", word: "write-up", icon: "cal" },
};

export const kindName = (doc: Pick<DocSummary, "kind" | "meeting">): string =>
  doc.kind === "pre" && doc.meeting?.notAMeeting ? "Document" : KIND[doc.kind].name;

export const topLine = (doc: Pick<DocSummary, "kind" | "meeting" | "origin">): string =>
  [kindName(doc), doc.origin?.from].filter(Boolean).join(" · ");

export function headingOf(doc: Pick<DocSummary, "kind" | "meeting" | "title" | "forDate">) {
  if (doc.title !== KIND[doc.kind].name && doc.title !== kindName(doc)) return doc.title;
  return new Date(`${doc.forDate}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

export const docIcon = (doc: Pick<DocSummary, "kind" | "meeting" | "attachment">): IconName =>
  doc.attachment?.page
    ? "dashboard"
    : KIND[doc.kind === "pre" && doc.meeting?.notAMeeting ? "document" : doc.kind].icon;

export type DocTab = "all" | "morning" | "meeting" | "routine" | "document" | "atlas";
type KindTab = Exclude<DocTab, "all">;

export const DOC_TABS: readonly { key: DocTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "morning", label: "Morning briefs" },
  { key: "meeting", label: "Meetings" },
  { key: "routine", label: "Routine reports" },
  { key: "document", label: "From your chats" },
  { key: "atlas", label: "From Atlas" },
];

export const isDocTab = (key: string | undefined): key is DocTab =>
  DOC_TABS.some((tab) => tab.key === key);

export function tabOf(doc: Pick<DocSummary, "kind" | "meeting">): KindTab | null {
  if (doc.kind === "pre" && doc.meeting?.notAMeeting) return null;
  return doc.kind === "pre" || doc.kind === "post" ? "meeting" : doc.kind;
}

export const inTab = (doc: DocSummary, tab: DocTab): boolean => tab === "all" || tabOf(doc) === tab;

export const KEEPS: Record<DocTab, string> = {
  all: "Briefs, routine reports and what Atlas made on its own stay seven days, documents from your chats thirty days, and a meeting's brief and write-up until the day after it. Every meeting stays on your Calendar.",
  morning: "The last seven days.",
  document: "The last thirty days. Each file also stays in its chat.",
  routine: "The last seven days of each routine's reports.",
  atlas: "The last seven days.",
  meeting:
    "Each meeting stays until the day after it. Its brief and write-up stay on your Calendar.",
};

export const shownAt = (doc: DocSummary): string => doc.meeting?.startsAt ?? doc.at;

export function groupOf(docs: readonly DocSummary[], tab: KindTab) {
  const label = DOC_TABS.find((t) => t.key === tab)?.label ?? tab;
  return { label, docs: docs.filter((doc) => tabOf(doc) === tab) };
}

interface DayOfDocs extends DayNamed {
  readonly day: string;
  readonly docs: DocSummary[];
}

export function dayGroups(docs: readonly DocSummary[], today: string): DayOfDocs[] {
  const byDay = new Map<string, DocSummary[]>();
  for (const doc of docs) byDay.set(doc.forDate, [...(byDay.get(doc.forDate) ?? []), doc]);
  return [...byDay.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([day, list]) => ({
      day,
      ...dayNamed(day, today),
      docs: list.sort((a, b) => shownAt(b).localeCompare(shownAt(a))),
    }));
}

export const CANT_READ = "Atlas can't read your documents right now.";

export const SOME_UNREAD = "Atlas couldn't read some of your documents just now.";

export const NONE_YET =
  "Atlas hasn't written you anything yet. Its briefs and write-ups land here.";

export function todayLine({ today, unread }: { today: number; unread: number }): string {
  const docs = (n: number) => `${n} ${n === 1 ? "document" : "documents"}`;
  if (today > 0) return `Atlas wrote ${docs(today)} for you today.`;
  return unread > 0
    ? `Nothing new today. ${unread} from this week you haven't read yet.`
    : "Nothing new today, and you've read this week's.";
}

export function arrivalWords(
  arrived: readonly Pick<DocSummary, "kind" | "meeting" | "title" | "forDate">[],
): string {
  if (arrived.length === 0) return "";
  const [only] = arrived;
  if (arrived.length === 1 && only) return `New, unread: ${kindName(only)}, ${headingOf(only)}`;
  return `${arrived.length} new unread documents`;
}
