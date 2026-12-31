// The Trail's words and order: its doors, its housekeeping and whose say-so each record went on.
import type { DocKind } from "../../api/documents";
import {
  isQuiet,
  type MonthBy,
  type TrailAttribution,
  type TrailPage,
  type TrailEntry,
} from "../../api/trail";

export { isQuiet };
import type { IconName } from "../../components/icon";
import { dateIn, daysFrom } from "../../lib/time";
import { KIND } from "../documents";

/** Whose say-so an action went on, as a filter of its own. */
type SayTab = "by:yes" | "by:asked" | "by:routine" | "by:rule" | "by:auto" | "by:once" | "by:own";
export type TrailTab =
  "all" | "actions" | "written" | "dismissed" | "grow" | "save" | "answer" | SayTab;

export const TRAIL_TABS: readonly { key: TrailTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "actions", label: "Actions" },
  { key: "written", label: "Written" },
  { key: "dismissed", label: "Dismissed" },
  { key: "grow", label: "Earned" },
  { key: "save", label: "Saved" },
  { key: "answer", label: "Answers" },
  { key: "by:yes", label: "On your yes" },
  { key: "by:asked", label: "You asked" },
  { key: "by:routine", label: "By a routine" },
  { key: "by:rule", label: "By your rules" },
  { key: "by:auto", label: "Auto Review" },
  { key: "by:once", label: "Allowed once" },
  { key: "by:own", label: "On its own" },
];

export const isTrailTab = (key: string | undefined): key is TrailTab =>
  TRAIL_TABS.some((tab) => tab.key === key);

const NONE_BY = "No actions this month went that way.";

export const EMPTY_SAYS: Record<TrailTab, string> = {
  "by:yes": NONE_BY,
  "by:asked": NONE_BY,
  "by:routine": NONE_BY,
  "by:rule": NONE_BY,
  "by:auto": NONE_BY,
  "by:once": NONE_BY,
  "by:own": NONE_BY,
  all: "Atlas hasn't done anything in your name yet.",
  actions: "No actions yet.",
  written: "Nothing written for you yet.",
  dismissed: "Nothing dismissed.",
  grow: "Nothing earned yet",
  save: "Nothing saved yet",
  answer: "No answers yet",
};

export const isWritten = (record: TrailEntry): boolean =>
  !isQuiet(record) && record.kind === "made" && !record.flags?.out && !record.value?.worth;

export const isAction = (record: TrailEntry): boolean => !isQuiet(record) && !isWritten(record);

export const inTab = (record: TrailEntry, tab: TrailTab, now: Date): boolean => {
  if (tab === "all") return true;
  if (tab === "actions") return isAction(record);
  if (tab === "written") return isWritten(record);
  if (tab === "dismissed") return false;
  const month = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  if (!record.at || Date.parse(record.at) < month) return false;
  const by = record.attribution?.by;
  const group = MONTH_GROUPS.find((one) => one.key === tab);
  if (group) return isAction(record) && !!by && group.kinds.includes(by.kind);
  const worth = record.value?.worth;
  if (tab === "answer") return worth === "answer";
  return typeof worth === "object" && worth.book === tab;
};

type ByKind = NonNullable<TrailAttribution["by"]>["kind"];

const LET_GO_BY = {
  rule: (name?: string) => (name ? `your rule “${name}”` : "your rule"),
  always_allow: (name?: string) => (name ? `Always allow on ${name}` : "Always allow"),
  auto_review: () => "Auto Review",
  allowed_once: () => "your Allow once earlier in this request",
  routine: (name?: string) => (name ? `your ${name} routine` : "your routine"),
} as const satisfies Partial<Record<ByKind, (name?: string) => string>>;

export const letGoBy = (kind: keyof typeof LET_GO_BY, name?: string): string =>
  LET_GO_BY[kind](name);

/** Whose say-so a record went on, naming truly what let it go: never the user's yes for something
 * nobody decided. */
export function byWords(by: TrailAttribution["by"]): string | null {
  if (!by) return null;
  switch (by.kind) {
    case "yes":
      return "On your yes";
    case "spoken":
      return "On your spoken yes";
    case "typed":
      return "On your typed yes";
    case "asked":
      return "You asked for it";
    case "routine":
      return `By ${letGoBy(by.kind, by.name)}`;
    case "rule":
    case "always_allow":
    case "auto_review":
    case "allowed_once":
      return `Allowed by ${letGoBy(by.kind, by.name)}`;
    case "own":
      return "On its own";
    case "round":
      return by.name ? `Started by the hourly round: ${by.name}` : "Started by the hourly round";
    case "tidy_up":
      return by.name
        ? `Started by the hourly tidy-up: ${by.name}`
        : "Started by the hourly tidy-up";
  }
}

export const byAtlasItself = (by: TrailAttribution["by"]): boolean =>
  by?.kind === "own" || by?.kind === "round" || by?.kind === "tidy_up";

export const isNoCardResult = (record: TrailEntry): boolean =>
  !!record.flags?.wentWithoutCard && !!record.flags?.unseen;

export const matches = (record: TrailEntry, find: string): boolean => {
  const words = find.trim().toLowerCase();
  const sent = record.receipt?.sent;
  const by = record.attribution?.by;
  return (
    !words ||
    [
      record.text,
      record.display?.detail ?? "",
      byWords(by) ?? "",
      by?.name ?? "",
      ...(sent ? [...(sent.to ?? []), sent.subject ?? "", sent.body] : []),
    ]
      .join(" ")
      .toLowerCase()
      .includes(words)
  );
};

const UNREAD: Record<string, string> = {
  files: "your files",
  documents: "your documents",
  learned: "what Atlas learned",
  runs: "what its routines did",
  trail: "its own record",
};

const andList = (words: readonly string[]) =>
  words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

const unreadSaid = (unread: readonly string[]): string =>
  `Atlas couldn't read ${andList(unread.map((store) => UNREAD[store] ?? store))} just now; the rest is below.`;

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function troubleSaid({
  first,
  failed,
  refetchFailed,
  writing,
  offline,
}: {
  first: TrailPage | undefined;
  failed: boolean;
  refetchFailed: boolean;
  writing: number;
  offline: boolean;
}): { line: string; partly: string | null; cantRead: string } {
  const cantRead = offline
    ? "This shows once Atlas can be reached again"
    : "Atlas can't read what it did right now";
  if (!first) {
    const line = failed
      ? offline
        ? "This shows once Atlas can be reached again."
        : "Atlas can't read what it did right now."
      : "Reading what Atlas did.";
    return { line, partly: null, cantRead };
  }
  if (refetchFailed) {
    return {
      line: PARTLY,
      partly: offline
        ? "Atlas hasn't answered yet; this is what it last showed."
        : "Atlas can't read what it did right now; this is what it last read.",
      cantRead,
    };
  }
  if (first.unreadable.length > 0)
    return { line: PARTLY, partly: unreadSaid(first.unreadable), cantRead };
  return {
    line: monthSaid(first.month) ?? todaySaid(first.today, writing),
    partly: null,
    cantRead,
  };
}

const PARTLY = "Atlas can't read all of what it did right now; what it can read is below.";

function todaySaid(today: TrailPage["today"], writing: number): string {
  const said = [
    today.did ? `took ${plural(today.did, "action", "actions")}` : "",
    today.made ? `made ${plural(today.made, "document", "documents")}` : "",
  ].filter(Boolean);
  const day = said.length ? `Today Atlas ${said.join(" and ")}` : "Nothing new today";
  return `${day}${writing ? `, with ${writing} being written now` : ""}.`;
}

const YES_KINDS: readonly ByKind[] = ["yes", "spoken", "typed"];
const MONTH_GROUPS: readonly {
  kinds: readonly ByKind[];
  /** Its filter, and its mark on a row. */
  key: SayTab;
  icon: IconName | null;
  said: (count: number, names: readonly string[]) => string;
}[] = [
  { kinds: YES_KINDS, key: "by:yes", icon: "yes", said: (n) => `${n} on your yes` },
  { kinds: ["asked"], key: "by:asked", icon: "chat", said: (n) => `${n} you asked for` },
  {
    kinds: ["routine"],
    key: "by:routine",
    icon: "repeat",
    said: (n, names) => `${n} by your ${names.length === 1 ? `${names[0]} routine` : "routines"}`,
  },
  {
    kinds: ["rule", "always_allow"],
    key: "by:rule",
    icon: "shield",
    said: (n) => `${n} under your rules`,
  },
  {
    kinds: ["auto_review"],
    key: "by:auto",
    icon: "yes",
    said: (n) => `${n} allowed by Auto Review`,
  },
  {
    kinds: ["allowed_once"],
    key: "by:once",
    icon: "key",
    said: (n) => `${n} allowed by your Allow once`,
  },
  {
    kinds: ["own", "round", "tidy_up"],
    key: "by:own",
    icon: null,
    said: (n) => `${n} on its own`,
  },
];

/** This month's actions by whose say-so each went on, those with any, for the filters; none where
 * they all went on one. */
export function monthParts(month: readonly MonthBy[]): { key: SayTab; count: number }[] {
  const parts = MONTH_GROUPS.map(({ kinds, key }) => ({
    key,
    count: month.reduce((sum, m) => sum + (m.by && kinds.includes(m.by.kind) ? m.count : 0), 0),
  })).filter((part) => part.count > 0);
  return parts.length > 1 ? parts : [];
}

export const isSayTab = (tab: TrailTab): tab is SayTab => tab.startsWith("by:");

/** The mark of whose say-so a record went on. */
export const byIcon = (by: TrailAttribution["by"]): IconName | null =>
  (by && MONTH_GROUPS.find(({ kinds }) => kinds.includes(by.kind))?.icon) ?? null;

export function monthSaid(month: readonly MonthBy[]): string | null {
  const countOf = (these: readonly MonthBy[]) => these.reduce((sum, m) => sum + m.count, 0);
  const total = countOf(month);
  if (total === 0) return null;
  const parts = MONTH_GROUPS.map(({ kinds, said }) => {
    const these = month.filter((m) => m.by && kinds.includes(m.by.kind));
    const names = [
      ...new Set(these.map((m) => m.by?.name).filter((name): name is string => !!name)),
    ];
    return these.length ? said(countOf(these), names) : "";
  }).filter(Boolean);
  const times = plural(total, "time", "times");
  if (parts.length === 0) return `This month Atlas acted in your name ${times}.`;
  const yes = countOf(month.filter((m) => m.by && YES_KINDS.includes(m.by.kind)));
  if (yes === total) return `This month Atlas acted in your name ${times}, every one on your yes.`;
  return `This month Atlas acted in your name ${times}: ${andList(parts)}.`;
}

/** The apps an action is filed under by name. */
const FILED_UNDER =
  /^(apollo|instantly|smartlead|quickbooks|xero|stripe|ramp|brex|slack|notion|linkedin|youtube)/;
/** The app its sentence names: "Updated Acme pilot in HubSpot". */
const SAID_IN = / in ([A-Z][\w.]*(?: [A-Z][\w.]*)?)(?=$|[:,.])/;

/** The app Atlas acted in, as its logo is filed; null where the record names none. */
export function appIn(record: TrailEntry): string | null {
  if (record.kind !== "did") return null;
  const filed = FILED_UNDER.exec(record.display?.from ?? "")?.[1];
  if (filed) return filed;
  const said = SAID_IN.exec(record.text)?.[1];
  return said ? said.toLowerCase().replace(/[^a-z0-9]+/g, "") : null;
}

function actionIcon(from: string): IconName {
  if (/^(email_draft|email_mutation|apollo|instantly|smartlead|inbox-sweep)/.test(from)) {
    return "mail";
  }
  if (from.startsWith("calendar")) return "cal";
  if (/^(spend|quickbooks|xero|stripe|ramp|brex|co_sign)/.test(from)) return "invoice";
  if (/^(slack|teams)/.test(from)) return "slack";
  if (/^(drive|sharepoint|notion)/.test(from)) return "doc";
  if (/^(linkedin|twitter|youtube)/.test(from)) return "globe";
  if (from === "deal_alert") return "deals";
  if (from === "chat") return "chat";
  if (from === "crm") return "crm";
  if (from === "coding_job") return "eng";
  if (from.startsWith("cron:") || from === "routine_saved") return "repeat";
  if (from === "briefing" || from === "weekly-review") return "sun";
  return "bolt";
}

/** A file by its name's ending, as Make marks the same kinds. */
function fileIcon(name: string): IconName {
  if (/\.(pptx?|key|odp)$/i.test(name)) return "computer";
  if (/\.(xlsx?|csv|ods|numbers)$/i.test(name)) return "sheet";
  if (/\.(png|jpe?g|gif|webp|svg)$/i.test(name)) return "camera";
  if (/\.(docx?|pdf|md|txt)$/i.test(name)) return "doc";
  if (/\.html?$/i.test(name)) return "browser";
  return "file";
}

const isDocKind = (key: string): key is DocKind => Object.hasOwn(KIND, key);

export function iconOf(record: TrailEntry): IconName {
  if (record.kind === "learned") return "book";
  const origin = record.display?.from ?? "";
  if (record.kind === "did") return actionIcon(origin);
  const doc = origin.startsWith("document:") ? origin.slice("document:".length) : "";
  if (isDocKind(doc)) return KIND[doc].icon;
  if (origin === "file") return fileIcon(record.text);
  if (origin === "meeting") return "mic";
  return "doc";
}

export function dayOf(at: string | null, now: Date, zone: string | undefined): string {
  if (!at) return "Earlier";
  const then = Date.parse(at);
  const days = -daysFrom(then, now.getTime(), zone);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  const year = (when: number | Date) => dateIn(when, zone, { year: "numeric" });
  return dateIn(then, zone, {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(year(then) === year(now) ? {} : { year: "numeric" }),
  }).replace(",", "");
}

interface Chore {
  holds: (record: TrailEntry) => boolean;
  said: (records: readonly TrailEntry[]) => string;
}

const from = (record: TrailEntry) => record.display?.from ?? "";

const CHORES: readonly Chore[] = [
  {
    holds: (r) => from(r) === "rolodex" || from(r) === "inbox-sweep",
    said: (records) => {
      const pages = records
        .filter((r) => from(r) === "rolodex")
        .reduce((sum, r) => sum + (r.display?.covers ?? 1), 0);
      if (pages) return `Kept ${plural(pages, "People page", "People pages")} up to date`;
      return records.some((r) => r.attribution?.inboxRun?.status === "success")
        ? "Read what's new into People"
        : "Couldn't read what's new into People";
    },
  },
  {
    holds: (r) => from(r).startsWith("cron:"),
    said: (records) => {
      const routines = new Set(records.map(from));
      if (routines.size > 1) return `Ran ${routines.size} of your routines`;
      const name = records[0]?.attribution?.by?.name;
      const ran = name ? `Ran your ${name} routine` : "Ran your routine";
      return records.length > 1 ? `${ran} ${records.length} times` : ran;
    },
  },
  {
    holds: (r) => from(r) === "atlas:check",
    said: (records) => `Checked ${plural(records.length, "open item", "open items")}`,
  },
  {
    holds: (r) => from(r).startsWith("atlas"),
    said: (records) => `Looked into ${plural(records.length, "thing", "things")} on its own`,
  },
  {
    holds: (r) => r.kind === "learned",
    said: (records) => `Learned ${plural(records.length, "thing", "things")} about how you work`,
  },
  {
    holds: (r) => from(r) === "subagent",
    said: (records) => `Started on ${plural(records.length, "part", "parts")} of your work`,
  },
  {
    holds: (r) => from(r) === "coding_job",
    said: (records) =>
      records.length === 1
        ? (records[0]?.text ?? "")
        : `Handed ${records.length} coding jobs to coding agents`,
  },
  {
    holds: (r) => from(r) === "routine_saved",
    said: (records) =>
      records.length === 1
        ? (records[0]?.text ?? "")
        : `Changed your routines ${records.length} times`,
  },
  {
    holds: (r) => from(r) === "cloud_computer",
    said: (records) =>
      records.length === 1
        ? "Worked on the cloud computer"
        : `Worked on the cloud computer ${records.length} times`,
  },
];

export function behindSaid(records: readonly TrailEntry[]): string {
  const kindOf = (record: TrailEntry) => CHORES.find(({ holds }) => holds(record));
  const said = CHORES.flatMap((chore) => {
    const these = records.filter((record) => kindOf(record) === chore);
    return these.length ? [chore.said(these)] : [];
  });
  const rest = records.filter((record) => !kindOf(record));
  if (rest.length) said.push(plural(rest.length, "other thing", "other things"));
  return said.join(" · ");
}
