// What each page's ask knows (old Atlas apps/desktop/src/renderer/views/atlas/page-asks.ts; old
// Atlas ADR-2009): per page, the words of its box and the page as the answer's ground, which is
// also what Atlas suggests asking from (`page.suggest`, use-suggested-asks.ts): no page carries a
// fixed list, except one example sentence on the Calendar, What Atlas did and Documents until Atlas
// writes it (Akash 2026-11-10, N1) (.scratch/atlas-suggestions/spec.md). A page that is one thing
// names it as its subject (a meeting, a Rolodex page, a document, by id), which the engine looks up
// for what it knows about it (.scratch/personal-suggestions/spec.md). Nothing here renders, so
// every page's ground is testable on its own. Each page adds its own.
import type { PageSubject } from "../../../contract/generated";
import type { DocumentsList, OpenDocument, ReaderSection } from "../../api/documents";
import type { MeetingRecord } from "../../api/meeting";
import type { AskChip, PageRef } from "../../api/page-ask";
import type { IconName } from "../../components/icon";
import { KIND } from "../documents/documents-words";

/** What a page hands its box. */
export interface PageAskSpec {
  page: PageRef;
  /** The page itself as the answer's first source. */
  source: { icon: IconName; label: string };
  /** The page's suggestions when the page itself says what they are (none on a recorded call
   * whose write-up isn't read); absent, the page asks Atlas for them. */
  asks?: readonly AskChip[];
  /** The box's words, which also name it. */
  placeholder: string;
  /** What pressing the Atlas line does, in the page's words. */
  cue: string;
  /** The cue as printed after "and" when its words do not start with Ask ("ask for a fix"). */
  seen?: string;
  /** The one sentence the line offers to ask, said or clicked, in a new chat (N1); only while
   * what it asks about exists. */
  example?: string;
}

/** Lines that are there, each once. */
const kept = (lines: readonly (string | null | undefined)[]): string[] => [
  ...new Set(lines.filter((line): line is string => !!line && line.trim() !== "")),
];

function askSpec(page: {
  kind: string;
  title: string;
  lines: readonly (string | null | undefined)[];
  /** The one thing the page is, by its id; none on a list. */
  subject?: PageSubject;
  asks?: readonly AskChip[];
  /** What the box says it is about: "this brief", "your documents". */
  about: string;
  source: PageAskSpec["source"];
  /** The box's own words, where "Ask about …" is not the page's job. */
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

/** A section's words as plain lines: its label, then its markdown, file names or lines. */
const sectionLines = (section: ReaderSection): string[] => [
  section.label,
  ...(section.md?.split("\n") ?? section.files?.map((file) => file.name) ?? section.lines ?? []),
];

/** `words`: the words of the file a chat's document or a routine's report is, which the reader
 * previews and its sections don't hold. */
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
    example: list?.documents.length ? "What files do I have?" : undefined,
    source: { icon: "doc", label: "Your documents" },
  });
}

export function calendarAsk(page: {
  /** The month on screen ("October 2026"). */
  month: string;
  /** Today's calls, as "10:00 Primetime". */
  today: readonly string[];
  /** The next call still to come, by its name. */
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
    example: page.connected ? "When's my next meeting?" : undefined,
    source: { icon: "cal", label: "Your calendar" },
  });
}

/** Memory: what Atlas learned, what it knows about the rep, their voice and their business. */
export function memoryAsk(page: {
  /** The part on screen ("Memory", "About you"). */
  section: string;
  /** Each part and how many lines it holds; null while it is read. */
  counts: readonly (readonly [string, number | null])[];
  /** What Atlas learned this week, newest first. */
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

/** Connectors: what needs the rep, what Atlas can see, what to connect next. */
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

/** Settings: the tab on screen. */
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
  /** The meeting's id, which Atlas looks it up by. */
  id: string;
  title: string;
  /** "Today, 2:30 to 3:00". */
  when: string;
  over: boolean;
  /** The people on it, the rep left out. */
  who: readonly string[];
  record: MeetingRecord | null;
  /** The write-up got a thumbs down: the box takes the note on it. */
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

/** A recorded call's suggestions: none until its write-up is read (nor when its reading failed);
 * then asked of Atlas when the page is viewed, like any page, from the meeting as the engine holds
 * it (.scratch/personal-suggestions/spec.md, 5). */
function afterTheCall(record: MeetingRecord): { asks?: readonly AskChip[] } {
  return record.read ? {} : { asks: [] };
}

/** A line every Rolodex page carries whatever it knows: its heading (the page's name, already its
 * title) and an Uncertainties line with none. */
const saysNothing = (line: string, name: string): boolean => {
  const said = line.trim().toLowerCase();
  return said === `# ${name.toLowerCase()}` || /^uncertainties: none\.?$/.test(said);
};

/** A Rolodex page: its box is Fix, whose words go to Atlas, which changes the page now (marked as
 * the user's word) or answers about them. */
export function rolodexPageAsk(page: {
  /** The page's path (people/priya-shah.md), which Atlas looks it up by. */
  path: string;
  name: string;
  /** How the box names them: a person's first name, a company's name. */
  short: string;
  /** "VP Sales, Northwind". */
  role: string | null;
  /** The page's markdown, line by line. */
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
    example: texts.length ? "Which emails went out this month?" : undefined,
    source: { icon: "layers", label: "What Atlas did" },
  });
}
