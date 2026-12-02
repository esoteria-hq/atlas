// The Trail's words and order (old Atlas apps/desktop/src/renderer/views/atlas/TrailData.ts and
// TrailScreen.tsx; old Atlas ADR-1991), redesigned in round 7 as the statement behind Home's month
// line: the doors it filters by, what folds away as housekeeping, whose say-so each record went on,
// each record's mark, the day it sits under, the line's account of the month, and what each store
// Atlas couldn't read holds.
import type { DocKind } from "../../api/documents";
import type { TrailPage, TrailRecord } from "../../api/trail";
import type { IconName } from "../../components/icon";
import { KIND } from "../documents";

/** What the list shows (Akash, round 6: redesign What Atlas did): everything, or one door of the
 * month line, so "What makes it up" on Home has an answer. */
export type TrailTab = "all" | "grow" | "save" | "answer";

export const TRAIL_TABS: readonly { key: TrailTab; label: string }[] = [
  { key: "all", label: "Everything" },
  { key: "grow", label: "Grow" },
  { key: "save", label: "Save" },
  { key: "answer", label: "Answers" },
];

export const isTrailTab = (key: string | undefined): key is TrailTab =>
  TRAIL_TABS.some((tab) => tab.key === key);

/** What an empty list says. */
export const EMPTY_SAYS: Record<TrailTab, string> = {
  all: "Atlas hasn't done anything in your name yet.",
  grow: "Nothing in Grow yet",
  save: "Nothing in Save yet",
  answer: "No answers yet",
};

/** The records a door lists: what makes up its figure, so only this month's (the rep's calendar
 * month, as the month line counts it); Everything lists all. */
export const inTab = (record: TrailRecord, tab: TrailTab, now = new Date()): boolean => {
  if (tab === "all") return true;
  const month = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  if (!record.at || Date.parse(record.at) < month) return false;
  if (tab === "answer") return record.worth === "answer";
  return typeof record.worth === "object" && record.worth.book === tab;
};

/** Atlas's own housekeeping, folded under its day: a read, a hold on the rep's own calendar,
 * something learned. Anything that reached someone, carries a door, or is a thing Atlas made stays
 * in the open. */
export const isQuiet = (record: TrailRecord): boolean =>
  !record.live &&
  !record.out &&
  !record.worth &&
  (record.kind === "learned" || record.kind === "did" || !!record.ack);

type ByKind = NonNullable<TrailRecord["by"]>["kind"];

const LET_GO_BY = {
  rule: (name?: string) => (name ? `your rule “${name}”` : "your rule"),
  always_allow: (name?: string) => (name ? `Always allow on ${name}` : "Always allow"),
  auto_review: () => "Auto Review",
  allowed_once: () => "your Allow once earlier in this request",
  routine: (name?: string) => (name ? `your ${name} routine` : "your routine"),
} as const satisfies Partial<Record<ByKind, (name?: string) => string>>;

/** What let work go without the user's yes ("your rule “…”", "Always allow on
 * vivek@esoteria.ai", "Auto Review", "your Friday recap routine"): What Atlas did's line and a
 * Result's rule box both name it so. */
export const letGoBy = (kind: keyof typeof LET_GO_BY, name?: string): string =>
  LET_GO_BY[kind](name);

/** Whose say-so a record went on, naming truly what let it go (.scratch/approvals-auto-review/
 * issues/07): "On your yes" (a click), "On your spoken yes", "On your typed yes" (a yes written in the
 * chat while its card showed), "You asked for it", "By your Friday
 * recap routine", "On its own", "Started by the hourly round: …" (with the round's reason, for a
 * Wake-up the round started), "Started by the hourly tidy-up: …" (with what changed, for one the
 * tidy-up started to redo a card out of date), and for work that went with no card "Allowed by your rule “…”",
 * "Allowed by Always allow on vivek@esoteria.ai", "Allowed by Auto Review" or "Allowed by your
 * Allow once earlier in this request". Never the user's yes
 * for something nobody decided. */
export function byWords(by: TrailRecord["by"]): string | null {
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

/** Work on Atlas's own say-so: its own reading, or a Wake-up the hourly round or tidy-up
 * started. */
export const byAtlasItself = (by: TrailRecord["by"]): boolean =>
  by?.kind === "own" || by?.kind === "round" || by?.kind === "tidy_up";

/** Work that went with no card of its own, a Result, which Home's Today's output lists until the
 * user has seen it: a send, an invite, a comment, an app change, a run's steps on the cloud computer, a
 * routine or skill saved; never a private note or hold. The engine decides which
 * (`went_without_card`). */
export const isNoCardResult = (record: TrailRecord): boolean =>
  !!record.wentWithoutCard && !!record.unseen;

/** Whether Find's words are in the record: what it says, whose say-so, and what went. */
export const matches = (record: TrailRecord, find: string): boolean => {
  const words = find.trim().toLowerCase();
  const sent = record.sent;
  return (
    !words ||
    [
      record.text,
      record.detail ?? "",
      byWords(record.by) ?? "",
      record.by?.name ?? "",
      ...(sent ? [...(sent.to ?? []), sent.subject ?? "", sent.body] : []),
    ]
      .join(" ")
      .toLowerCase()
      .includes(words)
  );
};

/** What each store Atlas couldn't read holds, in the glossary's words. */
const UNREAD: Record<string, string> = {
  files: "your files",
  documents: "your documents",
  learned: "what Atlas learned",
  runs: "what its routines did",
  trail: "its own record",
};

/** "a, b and c". */
const andList = (words: readonly string[]) =>
  words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

const unreadSaid = (unread: readonly string[]): string =>
  `Atlas couldn't read ${andList(unread.map((store) => UNREAD[store] ?? store))} just now; the rest is below.`;

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** What the page says when all is well and when it isn't: the Atlas line, the banner over a list
 * Atlas could only partly read, and the list's own words when it couldn't read any. */
export function troubleSaid({
  first,
  failed,
  refetchFailed,
  writing,
  offline,
  records = [],
  now = new Date(),
}: {
  first: TrailPage | undefined;
  failed: boolean;
  refetchFailed: boolean;
  writing: number;
  offline: boolean;
  /** What is read so far, for the month's account of what went out in the rep's name. */
  records?: readonly TrailRecord[];
  now?: Date;
}): { line: string; partly: string | null; cantRead: string } {
  const cantRead = offline
    ? "Atlas hasn't answered yet, so what it did can't be read right now"
    : "Atlas can't read what it did right now";
  if (!first) {
    const line = failed
      ? offline
        ? "Atlas hasn't answered yet, so it can't read what it did right now."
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
    line: monthSaid(records, now) ?? todaySaid(first.today, writing),
    partly: null,
    cantRead,
  };
}

const PARTLY = "Atlas can't read all of what it did right now; what it can read is below.";

/** Today on the Trail, without a zero clause: "Today Atlas took 2 actions and made 1 document",
 * or "Nothing new today"; and what is being written now. */
function todaySaid(today: TrailPage["today"], writing: number): string {
  const said = [
    today.did ? `took ${plural(today.did, "action", "actions")}` : "",
    today.made ? `made ${plural(today.made, "document", "documents")}` : "",
  ].filter(Boolean);
  const day = said.length ? `Today Atlas ${said.join(" and ")}` : "Nothing new today";
  return `${day}${writing ? `, with ${writing} being written now` : ""}.`;
}

/** The month's say-so groups, in the order the month's line names them: each kind of `by` in one,
 * so the parts add up to the month's total. */
/** The user's own yes on a card: a click, a spoken one or one written in the chat. */
const YES_KINDS: readonly ByKind[] = ["yes", "spoken", "typed"];
const MONTH_GROUPS: readonly {
  kinds: readonly ByKind[];
  said: (count: number, names: readonly string[]) => string;
}[] = [
  { kinds: YES_KINDS, said: (n) => `${n} on your yes` },
  { kinds: ["asked"], said: (n) => `${n} you asked for` },
  {
    kinds: ["routine"],
    said: (n, names) => `${n} by your ${names.length === 1 ? `${names[0]} routine` : "routines"}`,
  },
  { kinds: ["rule", "always_allow"], said: (n) => `${n} under your rules` },
  { kinds: ["auto_review"], said: (n) => `${n} allowed by Auto Review` },
  { kinds: ["allowed_once"], said: (n) => `${n} allowed by your Allow once` },
  { kinds: ["own", "round", "tidy_up"], said: (n) => `${n} on its own` },
];

/** The month in the rep's name, the first thing a rep checks here, over the same period as the
 * doors under it: how many times Atlas acted for them since the 1st and on whose say-so, every
 * kind of say-so counted so the parts add up. "This month Atlas acted in your name 5 times: 4 on
 * your yes and 1 by your Friday recap routine." None reached anyone: none said (the day's account
 * stands). */
export function monthSaid(records: readonly TrailRecord[], now: Date): string | null {
  const first = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  const out = records.filter((r) => r.out && r.at && Date.parse(r.at) >= first);
  if (out.length === 0) return null;
  const parts = MONTH_GROUPS.map(({ kinds, said }) => {
    const these = out.filter((r) => r.by && kinds.includes(r.by.kind));
    const names = [
      ...new Set(these.map((r) => r.by?.name).filter((name): name is string => !!name)),
    ];
    return these.length ? said(these.length, names) : "";
  }).filter(Boolean);
  const times = plural(out.length, "time", "times");
  if (parts.length === 0) return `This month Atlas acted in your name ${times}.`;
  const yes = out.filter((r) => r.by && YES_KINDS.includes(r.by.kind)).length;
  if (yes === out.length)
    return `This month Atlas acted in your name ${times}, every one on your yes.`;
  return `This month Atlas acted in your name ${times}: ${andList(parts)}.`;
}

/** An action's mark: the kind of work it was. */
function actionIcon(from: string): IconName {
  if (/^(email_draft|email_mutation|apollo|instantly|smartlead|inbox-sweep)/.test(from)) {
    return "mail";
  }
  if (from.startsWith("calendar")) return "cal";
  if (/^(spend|quickbooks|xero|stripe|ramp|brex|co_sign)/.test(from)) return "finance";
  if (/^(slack|teams)/.test(from)) return "slack";
  if (/^(drive|sharepoint|notion)/.test(from)) return "doc";
  if (/^(linkedin|twitter|youtube)/.test(from)) return "marketing";
  if (from === "deal_alert") return "sales";
  if (from === "chat") return "chat";
  if (from === "crm") return "crm";
  if (from === "coding_job") return "eng";
  if (from.startsWith("cron:") || from === "routine_saved") return "repeat";
  if (from === "briefing" || from === "weekly-review") return "sun";
  return "bolt";
}

const isDocKind = (key: string): key is DocKind => Object.hasOwn(KIND, key);

export function iconOf(record: TrailRecord): IconName {
  if (record.kind === "learned") return "book";
  if (record.kind === "did") return actionIcon(record.from ?? "");
  const doc = record.from?.startsWith("document:") ? record.from.slice("document:".length) : "";
  if (isDocKind(doc)) return KIND[doc].icon;
  if (record.from === "file") return "file";
  if (record.from === "meeting") return "mic";
  return "doc";
}

/** The day a record sits under: Today, Yesterday, else "Mon Sep 21" ("Mon Sep 21, 2025" from
 * another year); one with no time sits under Earlier. */
export function dayOf(at: string | null, now: Date): string {
  if (!at) return "Earlier";
  const date = new Date(at);
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(date)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return date
    .toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      ...(date.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }),
    })
    .replace(",", "");
}

/** One kind of Atlas's housekeeping and how a folded day sums it: which records it holds and the
 * words for them. */
interface Chore {
  holds: (record: TrailRecord) => boolean;
  said: (records: readonly TrailRecord[]) => string;
}

const from = (record: TrailRecord) => record.from ?? "";

/** Atlas's housekeeping by kind, in the order a folded day names them (issue 76): the Rolodex,
 * the user's routines, Open items checked, what its own work looked into, what it learned, the
 * parts of a request it started, the coding jobs it handed off, routines and skills it saved. */
const CHORES: readonly Chore[] = [
  {
    holds: (r) => from(r) === "rolodex" || from(r) === "inbox-sweep",
    said: (records) => {
      const pages = records
        .filter((r) => from(r) === "rolodex")
        .reduce((sum, r) => sum + (r.covers ?? 1), 0);
      if (pages) return `Kept ${plural(pages, "Rolodex page", "Rolodex pages")} up to date`;
      return records.some((r) => r.inboxRun?.status === "success")
        ? "Read what's new into your Rolodex"
        : "Couldn't read what's new into your Rolodex";
    },
  },
  {
    holds: (r) => from(r).startsWith("cron:"),
    said: (records) => {
      const routines = new Set(records.map(from));
      if (routines.size > 1) return `Ran ${routines.size} of your routines`;
      const name = records[0]?.by?.name;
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
];

/** A day's folded housekeeping in plain words with counts, never a list of its rows: "Kept 142
 * Rolodex pages up to date · Ran your mail digest routine · Checked 1 open item · Learned 3
 * things about how you work". Anything of no kind above is only counted, since its own words
 * (a card that didn't go reads as its summary) say less closed than opened. */
export function behindSaid(records: readonly TrailRecord[]): string {
  // Each record is the first kind that holds it.
  const kindOf = (record: TrailRecord) => CHORES.find(({ holds }) => holds(record));
  const said = CHORES.flatMap((chore) => {
    const these = records.filter((record) => kindOf(record) === chore);
    return these.length ? [chore.said(these)] : [];
  });
  const rest = records.filter((record) => !kindOf(record));
  if (rest.length) said.push(plural(rest.length, "other thing", "other things"));
  return said.join(" · ");
}
