// What each page's ask knows: the words of its box, and the page as the answer's ground.
import type { PageSubject } from "../../../contract/generated";
import type { DocumentsList, OpenDocument, ReaderSection } from "../../api/documents";
import type { MeetingRecord } from "../../api/meeting";
import type { AskChip, PageRef } from "../../api/page-ask";
import type { IconName } from "../../components/icon";
import { KIND } from "../documents/documents-words";

export interface PageAskSpec {
  page: PageRef;
  source: { icon: IconName; label: string };
  /** The page's own suggestions; absent, the page asks Atlas for them. */
  asks?: readonly AskChip[];
  placeholder: string;
  cue: string;
  seen?: string;
  example?: string;
}

const kept = (lines: readonly (string | null | undefined)[]): string[] => [
  ...new Set(lines.filter((line): line is string => !!line && line.trim() !== "")),
];

function askSpec(page: {
  kind: string;
  title: string;
  lines: readonly (string | null | undefined)[];
  subject?: PageSubject;
  asks?: readonly AskChip[];
  about: string;
  source: PageAskSpec["source"];
  placeholder?: string;
  cue?: string;
  seen?: string;
  example?: string;
}): PageAskSpec {
  const { example } = page;
  return {
    page: {
      kind: page.kind,
      title: page.title,
      lines: kept(page.lines),
      ...(page.subject && { subject: page.subject }),
    },
    source: page.source,
    ...(page.asks && { asks: page.asks }),
    placeholder: page.placeholder ?? `Ask about ${page.about}`,
    cue: page.cue ?? `Ask about ${page.about}`,
    ...(page.seen && { seen: page.seen }),
    ...(example && { example }),
  };
}

const sectionLines = (section: ReaderSection): string[] => [
  section.label,
  ...(section.md?.split("\n") ?? section.files?.map((file) => file.name) ?? section.lines ?? []),
];

export function documentAsk(
  { document: doc, sections }: OpenDocument,
  words?: string,
): PageAskSpec {
  const word = KIND[doc.kind].word;
  return askSpec({
    kind: "document",
    title: doc.title,
    lines: [doc.line, ...sections.flatMap(sectionLines), ...(words?.split("\n") ?? [])],
    subject: { kind: "document", id: doc.id },
    about: `this ${word}`,
    source: { icon: "doc", label: `This ${word}` },
  });
}

export function documentsListAsk(list: DocumentsList | undefined): PageAskSpec {
  const titles = list?.documents.map((doc) => doc.title) ?? [];
  return askSpec({
    kind: "documents list",
    title: "Documents",
    lines: [
      list?.counts.unread ? `Unread: ${list.counts.unread}` : null,
      ...titles.slice(0, 30).map((title) => `Document: ${title}`),
    ],
    about: "your documents",
    placeholder: "Find a document, or ask about what is in them",
    cue: "Ask about your documents",
    ...(list?.documents.length ? { example: "What files do I have?" } : {}),
    source: { icon: "doc", label: "Your documents" },
  });
}

export function calendarAsk(page: {
  month: string;
  today: readonly string[];
  next: string | null;
  connected: boolean;
}): PageAskSpec {
  return askSpec({
    kind: "calendar",
    title: page.month,
    lines: page.connected
      ? [
          page.today.length ? `Today: ${page.today.join(" · ")}` : "Nothing on today",
          page.next ? `Next: ${page.next}` : null,
        ]
      : ["No calendar connected"],
    about: "your calendar",
    ...(page.connected ? { example: "When's my next meeting?" } : {}),
    source: { icon: "cal", label: "Your calendar" },
  });
}

export function memoryAsk(page: {
  section: string;
  counts: readonly (readonly [string, number | null])[];
  week: readonly string[];
}): PageAskSpec {
  return askSpec({
    kind: "memory",
    title: page.section,
    lines: [
      ...page.counts.map(([name, n]) =>
        n === null ? null : `${name}: ${n} ${n === 1 ? "line" : "lines"}`,
      ),
      ...page.week.map((line) => `Learned this week: ${line}`),
    ],
    about: "what Atlas remembers",
    source: { icon: "book", label: "Memory" },
  });
}

export function connectorsAsk(page: {
  on: readonly string[];
  need: readonly string[];
}): PageAskSpec {
  return askSpec({
    kind: "connectors list",
    title: "Connectors",
    lines: [
      ...page.on.map((name) => `Connected: ${name}`),
      ...page.need.map((name) => `Needs you: ${name}`),
    ],
    about: "your connectors",
    placeholder: "Ask what to connect, or what Atlas can see",
    cue: "Ask about your connectors",
    source: { icon: "plug", label: "Your connectors" },
  });
}

export function settingsAsk(page: { tab: string }): PageAskSpec {
  return askSpec({
    kind: "settings",
    title: page.tab,
    lines: [`Settings tab: ${page.tab}`],
    about: "your settings",
    cue: "Ask about your settings",
    source: { icon: "gear", label: "Your settings" },
  });
}

export function meetingAsk(page: {
  id: string;
  title: string;
  when: string;
  over: boolean;
  who: readonly string[];
  record: MeetingRecord | null;
  note: boolean;
}): PageAskSpec {
  const record = page.record;
  const base = askSpec({
    kind: "meeting",
    title: page.title,
    lines: [
      page.when,
      page.who.length ? `With ${page.who.join(", ")}` : null,
      record?.summary.split("\n")[0],
      ...(record?.decisions ?? []).map((decision) => `Decided: ${decision}`),
      ...(record?.yours ?? []).map((c) => `To do: ${c.task} (you)`),
      ...(record?.theirs ?? []).map((c) => `To do: ${c.task} (${c.who})`),
      ...(record?.unconfirmed ?? []).map((c) => `To do: ${c.task}`),
    ],
    subject: { kind: "meeting", id: page.id },
    ...(page.over && record && afterTheCall(record)),
    about: page.over ? "this call" : "this meeting",
    source: { icon: "cal", label: "This meeting" },
  });
  if (!page.note) return base;
  return { ...base, placeholder: "What was off in the write-up?" };
}

function afterTheCall(record: MeetingRecord): { asks?: readonly AskChip[] } {
  return record.review?.read ? {} : { asks: [] };
}

const saysNothing = (line: string, name: string): boolean => {
  const said = line.trim().toLowerCase();
  return said === `# ${name.toLowerCase()}` || /^uncertainties: none\.?$/.test(said);
};

export function rolodexPageAsk(page: {
  path: string;
  name: string;
  short: string;
  role: string | null;
  body: readonly string[];
}): PageAskSpec {
  return askSpec({
    kind: "rolodex",
    title: page.name,
    lines: [page.role, ...page.body.filter((line) => !saysNothing(line, page.name))],
    subject: { kind: "rolodex", id: page.path },
    about: page.short,
    placeholder: `Ask about ${page.short}, or fix this page`,
    cue: `Fix ${page.short}'s page`,
    seen: "ask for a fix",
    source: { icon: "people", label: `${page.short}'s page` },
  });
}

export function trailAsk(texts: readonly string[]): PageAskSpec {
  return askSpec({
    kind: "trail list",
    title: "Trail",
    lines: texts.slice(0, 30).map((text) => `Trail: ${text}`),
    about: "what Atlas did",
    placeholder: "Ask what Atlas did, or find something it did",
    ...(texts.length ? { example: "Which emails went out this month?" } : {}),
    source: { icon: "layers", label: "Activity" },
  });
}
