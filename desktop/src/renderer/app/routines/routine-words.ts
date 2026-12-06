// Routines in words (old Atlas apps/desktop/src/renderer/views/atlas/RoutinesModel.ts and
// RoutinesSentence.ts; old Atlas ADR-1779, ADR-1902, ADR-1914): when a run happened and when the next
// one is, a card's last run, the rows of its runs this week (each run's outcome in its own words),
// how often it runs, a routine as the sentence Edit starts from, and when a routine runs in one
// line (its chat card). Never the instruction Atlas keeps for its runs.
import type { RoutineTrigger } from "../../../contract/generated";
import {
  type Routine,
  type RoutineReading,
  type RoutineSuggestion,
  type Run,
  type SkipReason,
  endsSaid,
  eventSaid,
  scheduleSaid,
  watchingSaid,
} from "../../api/routines";
import { clockIn, dateIn, daysFrom, monthDayOf, nextWhenOf, weekdayOf } from "../../lib/time";
import { cap, lower } from "../../lib/words";

/** What a routine that is off does, as a row says it. */
export const READS_NOTHING = "off, reads nothing";

/** When a run happened, as a row says it: "7:02 am", "yesterday 7:01 am", "Tue 7:03 am", "Sep 18";
 * on the clock of `zone`, the user's time zone, when given, else this computer's. */
export function runWhen(iso: string, now: Date, zone?: string | null): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const ago = -daysFrom(at.getTime(), now.getTime(), zone);
  if (ago === 0) return clockIn(at, zone);
  if (ago === 1) return `yesterday ${clockIn(at, zone)}`;
  if (ago < 7) return `${weekdayOf(at, zone)} ${clockIn(at, zone)}`;
  return monthDayOf(at, zone);
}

/** When a routine runs next: "today 6:00 am", "tomorrow 3:20 am", "Mon 7:00 am", "Oct 1, 9:00 am";
 * on the clock of `zone`, the user's time zone, when given, else this computer's. */
export function nextWhen(iso: string, now: Date, zone?: string | null): string {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? "" : nextWhenOf(at, now, zone);
}

/** Why a run was skipped, in the rep's words; a reason with no words says only "skipped", never a
 * guess. */
const SKIP_WHY: Partial<Record<SkipReason, string>> = {
  budget: "over this month's budget",
  noModelKey: "no model key is set",
  alreadyRunning: "it was already running",
  readingMail: "still reading your mail",
};

/** A skip the rep caused (the routine was off then) is not news about the routine. */
const counts = (run: Run) => !(run.status === "skipped" && run.skipped === "off");

/** This week's runs that say something, newest first; none for one whose work keeps no runs. */
const runsOf = (r: Routine) => (r.hasRuns ? r.runs.filter(counts) : []);

/** The tool a routine waits on (its last run was skipped for want of it), or null. */
export function waitsOn(r: Routine): string | null {
  const last = runsOf(r)[0];
  return last?.status === "skipped" && last.skipped === "waitsOnTool" ? (last.tool ?? null) : null;
}

/** The Connectors shelf the tool a routine waits on sits on, or null. */
export function waitsOnShelf(r: Routine): string | null {
  const last = runsOf(r)[0];
  return waitsOn(r) ? (last?.shelf ?? null) : null;
}

/** A sentence to sit after a dot in a row: its end stop gone. */
const inRow = (text: string) => text.replace(/[.\s]+$/, "");

/** Markdown a run wrote as one plain line: its marks and line breaks gone. */
export const plainLine = (text: string) =>
  text
    .split("\n")
    .map((line) => line.replace(/^[#>*\-\s]+/, "").trim())
    .filter(Boolean)
    .join(" ")
    .replace(/[*_`]/g, "");

/** When a run happened, as its card's last-run line says it: "today 9:00 am", "yesterday 8:00 pm",
 * "Tue 7:03 am", "Sep 18". */
export function dayClock(iso: string, now: Date, zone?: string | null): string {
  const when = runWhen(iso, now, zone);
  return /^\d/.test(when) ? `today ${when}` : when;
}

/** When a run happened, as its row says it in bold: "Today, 9:00 am", "Yesterday, 8:00 pm",
 * "Monday, 9:00 am", "Sep 18, 9:00 am". */
export function runAt(iso: string, now: Date, zone?: string | null): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const ago = -daysFrom(at.getTime(), now.getTime(), zone);
  const day =
    ago === 0
      ? "Today"
      : ago === 1
        ? "Yesterday"
        : ago < 7
          ? dateIn(at, zone, { weekday: "long" })
          : monthDayOf(at, zone);
  return `${day}, ${clockIn(at, zone)}`;
}

/** A run's short outcome, from what the run itself recorded: the heading it gave its card,
 * "Nothing new" for a check that found nothing, or where it stands; "" for a run that ran and gave
 * no heading, whose own words say the rest. Never words the run didn't produce. */
export function runOutcome(run: Run): string {
  switch (run.status) {
    case "ready":
      return "Queued";
    case "running":
      return "Running now";
    case "waiting":
      // What it waits on, in the user's words ("Paused at its spending limit").
      return run.said?.trim() || "Waiting";
    case "stopped":
      return "Stopped";
    case "failed":
      return "Didn't finish";
    case "skipped":
      return run.skipped === "waitsOnTool" && run.tool ? `Waited on ${run.tool}` : "Skipped";
    case "ran":
      if (run.quiet) return "Nothing new";
      if (run.heading?.trim()) return run.heading.trim();
      if (run.said?.trim()) return "";
      return run.made ? `Made ${run.made}` : "Nothing new to report";
  }
}

/** Whether `runOutcome` gave the run's own words (its heading, what it waits on), not Atlas's. */
const runsOwnOutcome = (run: Run) =>
  (run.status === "ran" && !run.quiet && !!run.heading?.trim()) ||
  (run.status === "waiting" && !!run.said?.trim());

/** What a run said, under its outcome: its own words, why it was skipped, or what happens after a
 * run that didn't finish. */
function runText(run: Run): string {
  if (run.status === "failed") return "It tries again on its next run.";
  // A waiting run's words are what it waits on, already its outcome.
  if (run.status === "waiting") return "";
  if (run.status === "skipped") {
    if (run.skipped === "waitsOnTool") return "";
    return run.said || SKIP_WHY[run.skipped ?? "other"] || "";
  }
  return run.said?.trim() ?? "";
}

/** A card's last-run line: "last run today 9:00 am · nothing new", its outcome or else its own
 * words in one line (the card cuts it); "waits on a CRM" for one whose last run waited on a tool;
 * null when it hasn't run, or while it is stuck, where its Stuck line says where it stands. */
export function lastRunWords(r: Routine, now: Date, zone?: string | null): string | null {
  const last = runsOf(r)[0];
  if (!last || r.stuck) return null;
  const tool = waitsOn(r);
  if (tool) return `waits on ${tool}`;
  // The card already names the routine: "last run 7:02 am · 0 waiting for your yes".
  const lead = `${r.name}:`.toLowerCase();
  const own = plainLine(runText(last));
  const said = own.toLowerCase().startsWith(lead) ? own.slice(lead.length).trim() : own;
  // Atlas's own words for an outcome sit in the line low ("nothing new"); the run's own words
  // keep their capitals, since a first word may be a name ("Nina leads sales at Fabrikam").
  const outcome = runOutcome(last);
  const words = !outcome ? said : runsOwnOutcome(last) ? outcome : lower(outcome);
  return `last run ${dayClock(last.at, now, zone)}${words ? ` · ${inRow(words)}` : ""}`;
}

/** How many rows a routine's runs list before the rest fold into one line. */
export const RUN_ROWS = 10;

/** One row of a routine's runs: when (in bold), its short outcome, what it said, and whether it
 * found something. */
export interface RunRow {
  taskId?: string;
  /** The document the run wrote: a brief's, which its row opens. */
  documentId?: string;
  at: string;
  outcome: string;
  /** Its own words, whole; the row shows two lines of them and the rest on a click. */
  text: string;
  /** `text` is only the start of its words: the row reads the rest when it opens. */
  cut?: boolean;
  /** It ran and brought something back (not a quiet check, a skip or a failure). */
  found: boolean;
  /** The book of the money it found, when there is any. */
  book?: "grow" | "save" | null;
}

/** A routine's runs this week as rows: runs in a row that said the same thing and kept no task
 * of their own (skips) are one row with their span ("12:11 pm to 1:31 pm, 9 runs"), newest first,
 * then one line for the rest of the week. */
export function runRows(r: Routine, now: Date, zone?: string | null): RunRow[] {
  const groups: { key: string; first: Run; last: Run; n: number }[] = [];
  for (const run of runsOf(r)) {
    const key = `${runOutcome(run)}\n${runText(run)}`;
    const group = groups.at(-1);
    if (group && group.key === key && !run.taskId && !group.first.taskId) {
      group.last = run;
      group.n++;
    } else groups.push({ key, first: run, last: run, n: 1 });
  }
  const rows: RunRow[] = groups.slice(0, RUN_ROWS).map(({ first, last, n }) => {
    const [from, to] = [runWhen(last.at, now, zone), runWhen(first.at, now, zone)];
    return {
      taskId: first.taskId,
      documentId: first.documentId,
      // Runs in the same minute are one time, not "2:27 pm to 2:27 pm".
      at:
        n === 1
          ? runAt(first.at, now, zone)
          : from === to
            ? `${cap(to)}, ${n} runs`
            : `${cap(from)} to ${to}, ${n} runs`,
      outcome: runOutcome(first),
      text: runText(first),
      // A failed run's row says what happens next, not its words.
      cut: first.status === "failed" ? undefined : first.cut,
      found: first.status === "ran" && !first.quiet && !!(first.heading || first.said),
      ...(first.book && { book: first.book }),
    };
  });
  const rest = groups.slice(RUN_ROWS);
  const n = rest.reduce((sum, group) => sum + group.n, 0);
  const oldest = rest.at(-1)?.last;
  if (oldest) {
    rows.push({
      at: `Back to ${runWhen(oldest.at, now, zone)}`,
      outcome: `${n} earlier ${n === 1 ? "run" : "runs"} this week`,
      text: "",
      found: false,
    });
  }
  return rows;
}

/** How often a routine runs, as its card and panel say it: "Every weekday at 9 am", with a zone
 * only when the user named another place's, and what it watches; a built-in's own words. */
export function howOften(r: Pick<Routine, "trigger" | "cadence">): string {
  const trigger = r.trigger;
  if (trigger?.kind === "schedule") {
    const watching = watchingSaid(trigger);
    return `${scheduleSaid(trigger.cron)}${trigger.timezone ? ` (${trigger.timezone})` : ""}${watching ? `, ${watching}` : ""}`;
  }
  if (trigger?.kind === "once") return "Once";
  return eventSaid(trigger) ?? cap(r.cadence);
}

/** A routine as the sentence Edit starts from: when it runs and what it does in the user's words
 * (its description; Atlas reads the change against the instruction it keeps), including when it
 * ends so the reader keeps it until the user removes or changes it. */
export function sentenceOf(r: Pick<Routine, "cadence" | "does" | "endsAt" | "timezone">): string {
  const sentence = r.does ? `${cap(r.cadence)}, ${lower(r.does)}` : cap(r.cadence);
  if (r.endsAt == null) return sentence;
  const end = new Date(r.endsAt * 1000).toLocaleString("en-US", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: r.timezone,
  });
  return `${sentence.replace(/[.\s]+$/, "")}. Stop on ${end}.`;
}

/** The row's words for a schedule, at most 40 characters. */
export function cadenceOf(runs: string): string {
  const said = lower(runs);
  return said.length <= 40 ? said : `${said.slice(0, 39).replace(/\s+\S*$/, "")}…`;
}

/** When a routine runs, in one line: "Every Friday at 9 am · next Fri Oct 16", with the pages it
 * watches and its end date. A zone is named only when the user named another place's; the user's
 * own goes unsaid. */
export function whenSaid(
  trigger: RoutineTrigger | null | undefined,
  nextAt: number | null,
  endsAt?: number | null,
): string {
  const ends = endsSaid(endsAt);
  return `${runsSaid(trigger, nextAt)}${ends ? ` · until ${ends}` : ""}`;
}

function runsSaid(trigger: RoutineTrigger | null | undefined, nextAt: number | null): string {
  const schedule = trigger?.kind === "schedule" ? trigger.cron : null;
  const timezone =
    trigger?.kind === "schedule" || trigger?.kind === "once" ? trigger.timezone : null;
  const zone =
    timezone && timezone !== Intl.DateTimeFormat().resolvedOptions().timeZone
      ? ` (${timezone})`
      : "";
  const watching = watchingSaid(trigger);
  const runs = `${schedule ? scheduleSaid(schedule) : "Once"}${zone}${watching ? `, ${watching}` : ""}`;
  if (nextAt === null) return eventSaid(trigger) ?? runs;
  const next = new Date(nextAt * 1000).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(schedule ? {} : { hour: "numeric", minute: "2-digit" }),
    timeZone: timezone ?? undefined,
  });
  return `${runs} · ${schedule ? "next " : ""}${next.replace(",", "").replace(/\s?(AM|PM)$/, (m) => m.toLowerCase())}`;
}

/** The Routines page's fixed words (the approved design, 2026-12-06). */
export const PAGE_WORDS = {
  suggested: "Suggested for you",
  yours: "Your routines",
  ideas: "Ideas that fit your apps",
  own: "Atlas's own",
  ownAbout: "Built in. Atlas runs these for every meeting and morning.",
  comingUp: "Coming up",
  reads: "What routines can read",
  connectMore: "Connect more",
  noApps: "No apps connected yet.",
  paused: "Reading is paused.",
  say: "Tell Atlas what to do, and when",
  sayExample: "Tell Atlas what to do, and when: “Every Friday at 4, send me the week's pipeline”",
  send: "Make the routine",
  templates: "Start from a template",
  startFrom: "Start from",
  add: "Add routine",
  change: "Change it first",
  notNow: "Not now",
  latest: "Latest",
  noneYet:
    "A routine is something Atlas does for you on a schedule or when something happens. Say one above, add a suggestion, or start from an idea below.",
} as const;

/** Run now's key on a routine's row, named for it. */
export const runNowLabel = (name: string) => `Run ${name} now`;

/** The key that opens the template menu from the foot of a list of some of them: "All 10". */
export const allOf = (n: number) => `All ${n}`;

/** A suggestion as the sentence the composer opens with when the user changes it first: when it
 * runs, then the instruction its Add saves, on one line. */
export const suggestionSentence = (s: Pick<RoutineSuggestion, "cadence" | "instruction">) =>
  `${cap(s.cadence)}, ${lower((s.instruction ?? "").split(/\s+/).join(" ").trim())}`;

/** A suggestion as Atlas already reads it, so New routine opened on its words needs no reading
 * until they change; null for one with no words of its own. */
export function suggestionReading(s: RoutineSuggestion): RoutineReading | null {
  if (!s.instruction || !s.schedule) return null;
  return {
    name: s.name,
    description: `${cap(s.what)}.`,
    trigger: { kind: "schedule", cron: s.schedule },
    scheduleSaid: cap(s.cadence),
    task: s.instruction,
  };
}

/** When a suggestion would run, before it is added, and when first: "Would run every Sunday at 6
 * pm · first tomorrow 6:00 pm", on the clock of `zone`, the user's time zone. */
export const wouldRun = (
  s: Pick<RoutineSuggestion, "cadence" | "next">,
  now: Date,
  zone: string | null | undefined,
) => `Would run ${lower(s.cadence)}${s.next ? ` · first ${nextWhen(s.next, now, zone)}` : ""}`;

const COUNTS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
/** A small count in words, a larger one in figures. */
const counted = (n: number) => COUNTS[n] ?? String(n);
const routinesWord = (n: number) => (n === 1 ? "routine" : "routines");

/** The page's first line, before what the month put in play: how many of the user's routines run
 * and which runs next (the first of theirs Atlas lists to come, `next`; until that list is read,
 * or when it holds none of theirs in its days, the soonest next run of those on and not stuck,
 * which is where Atlas's list starts); with none of theirs, Atlas's own that are on and what it
 * suggests. When is said on the clock of `zone`, the user's time zone. */
export function summarySaid({
  mine,
  ownOn,
  suggested,
  next,
  now,
  zone,
}: {
  mine: readonly Routine[];
  ownOn: number;
  suggested: number;
  next?: { name: string; at: string } | null;
  now: Date;
  zone: string | null | undefined;
}): string {
  if (mine.length === 0) {
    const own = ownOn ? ` Atlas's own ${counted(ownOn)} ${ownOn === 1 ? "is" : "are"} on` : "";
    const found = suggested
      ? `${own ? ", and it" : " Atlas"} found ${suggested} ${routinesWord(suggested)} worth adding`
      : "";
    return `Nothing of yours yet.${own}${found}${own || found ? "." : ""}`;
  }
  const on = mine.filter((r) => r.on);
  const soonest = on
    .filter((r) => r.next && !r.stuck)
    .sort((a, b) => (a.next ?? "").localeCompare(b.next ?? ""))[0];
  const first = next ?? (soonest?.next ? { name: soonest.name, at: soonest.next } : null);
  const running = on.length ? `${on.length} of your routines running` : "None of your routines on";
  return first ? `${running} · next is ${first.name}, ${nextWhen(first.at, now, zone)}` : running;
}

/** A day of Coming up ("2026-10-12"), seen from `today` ("2026-10-09"): "Today", "Tomorrow",
 * else its weekday ("Mon"). */
export function dayHeading(day: string, today: string): string {
  const noon = (date: string) => Date.parse(`${date}T12:00:00Z`);
  const ahead = Math.round((noon(day) - noon(today)) / 86_400_000);
  if (ahead === 0) return "Today";
  if (ahead === 1) return "Tomorrow";
  return new Date(noon(day)).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
}

/** "1 run", "5 runs". */
export const runsCounted = (n: number) => `${n} ${n === 1 ? "run" : "runs"}`;
