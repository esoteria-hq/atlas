// Routines in words: when runs happen, a card's last run, its runs this week, and how often it
// runs.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/RoutinesModel.ts and
// RoutinesSentence.ts.
import type { RoutineStopReason, RoutineTrigger } from "../../../contract/generated";
import {
  type Routine,
  type RoutineReading,
  type RoutineSuggestion,
  type Run,
  type SkipReason,
  endsSaid,
  eventSaid,
  scheduleSaid,
  sentenceOf,
  watchingSaid,
} from "../../api/routines";

export { sentenceOf };
import { clockIn, dateIn, daysFrom, monthDayOf, nextWhenOf, weekdayOf } from "../../lib/time";
import { cap, lower } from "../../lib/words";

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

const SKIP_WHY: Partial<Record<SkipReason, string>> = {
  budget: "over this month's budget",
  noModelKey: "no model key is set",
  alreadyRunning: "it was already running",
  readingMail: "still reading your mail",
};

const counts = (run: Run) => !(run.status === "skipped" && run.skip.reason === "off");

const runsOf = (r: Routine) => (r.hasRuns ? r.runs.filter(counts) : []);

export function waitsOn(r: Routine): string | null {
  const last = runsOf(r)[0];
  return last?.status === "skipped" && last.skip.reason === "waitsOnTool"
    ? (last.skip.tool ?? null)
    : null;
}

export function waitsOnShelf(r: Routine): string | null {
  const last = runsOf(r)[0];
  return waitsOn(r) && last?.status === "skipped" ? (last.skip.shelf ?? null) : null;
}

const inRow = (text: string) => text.replace(/[.\s]+$/, "");

export const plainLine = (text: string) =>
  text
    .split("\n")
    .map((line) => line.replace(/^[#>*\-\s]+/, "").trim())
    .filter(Boolean)
    .join(" ")
    .replace(/[*_`]/g, "");

export function dayClock(iso: string, now: Date, zone?: string | null): string {
  const when = runWhen(iso, now, zone);
  return /^\d/.test(when) ? `today ${when}` : when;
}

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

function firstFailureLine(said?: string | null): string {
  const trimmed = said?.trim();
  if (!trimmed) return "";
  const first =
    trimmed
      .split("\n")
      .find((line) => line.trim())
      ?.trim() ?? "";
  return first.length <= 120 ? first : `${first.slice(0, 119).replace(/\s+\S*$/, "")}…`;
}

/** A run's short outcome, from what the run itself recorded; "" when it gave no heading. */
export function runOutcome(run: Run): string {
  switch (run.status) {
    case "ready":
      return "Queued";
    case "running":
      return "Running now";
    case "waiting":
      return run.output?.said?.trim() || "Waiting";
    case "stopped":
      return "Stopped";
    case "failed": {
      const reason = firstFailureLine(run.output?.said);
      return reason ? `Failed: ${reason}` : "Didn't finish";
    }
    case "skipped":
      return run.skip.reason === "waitsOnTool" && run.skip.tool
        ? `Waited on ${run.skip.tool}`
        : "Skipped";
    case "ran":
      if (run.output?.quiet) return "Nothing new";
      if (run.output?.heading?.trim()) return run.output.heading.trim();
      if (run.output?.said?.trim()) return "";
      return run.output?.made ? `Made ${run.output.made}` : "Nothing new to report";
  }
}

const runsOwnOutcome = (run: Run) =>
  (run.status === "ran" && !run.output?.quiet && !!run.output?.heading?.trim()) ||
  (run.status === "waiting" && !!run.output?.said?.trim()) ||
  (run.status === "failed" && !!run.output?.said?.trim());

function runText(run: Run): string {
  if (run.status === "failed") {
    return run.output?.said?.trim() || "It tries again on its next run.";
  }
  if (run.status === "waiting") return "";
  if (run.status === "skipped") {
    if (run.skip.reason === "waitsOnTool") return "";
    return run.said || SKIP_WHY[run.skip.reason ?? "other"] || "";
  }
  return run.output?.said?.trim() ?? "";
}

/** Inline total run and failure counts for a routine; null when it has never run. */
export function runCountWords(r: Pick<Routine, "runCount" | "failureCount">): string | null {
  const runs = r.runCount ?? 0;
  const failures = r.failureCount ?? 0;
  if (runs <= 0) return null;
  const total = `${runs} ${runs === 1 ? "run" : "runs"}`;
  return failures > 0 ? `${total} · ${failures} failed` : total;
}

const STOP_REASON_LABELS: Record<RoutineStopReason, string> = {
  user_asked: "Paused by request",
  watch_finished: "Watch finished",
  deadline_passed: "Deadline passed",
  recurring_auth_failure: "Sign-in kept failing",
  too_noisy: "Too noisy",
  not_useful: "Not useful",
  replaced: "Replaced",
  other: "Other",
};

export const DELETE_REASONS: readonly { value: RoutineStopReason; label: string }[] = [
  { value: "too_noisy", label: "Too noisy" },
  { value: "not_useful", label: "Not useful" },
  { value: "watch_finished", label: "Watch finished" },
  { value: "replaced", label: "Replaced" },
  { value: "other", label: "Other" },
];

/** Human-readable pause or delete reason, with optional note. */
export function stopReasonLabel(
  reason?: RoutineStopReason | null,
  note?: string | null,
): string | null {
  const base = reason ? STOP_REASON_LABELS[reason] : null;
  const cleaned = note?.trim() || null;
  if (base && cleaned) return `${base}: ${cleaned}`;
  return base ?? cleaned;
}

/** A card's last-run line; null when it hasn't run, or while it is stuck. */
export function lastRunWords(r: Routine, now: Date, zone?: string | null): string | null {
  const last = runsOf(r)[0];
  if (!last || r.stuck) return null;
  const tool = waitsOn(r);
  if (tool) return `waits on ${tool}`;
  const lead = `${r.name}:`.toLowerCase();
  const own = plainLine(runText(last));
  const said = own.toLowerCase().startsWith(lead) ? own.slice(lead.length).trim() : own;
  const outcome = runOutcome(last);
  const words = !outcome ? said : runsOwnOutcome(last) ? outcome : lower(outcome);
  return `last run ${dayClock(last.at, now, zone)}${words ? ` · ${inRow(words)}` : ""}`;
}

export const RUN_ROWS = 10;

export interface RunRow {
  taskId?: string;
  documentId?: string;
  at: string;
  outcome: string;
  text: string;
  cut?: boolean;
  found: boolean;
  skipped?: boolean;
  failed?: boolean;
}

export function runRows(r: Routine, now: Date, zone?: string | null): RunRow[] {
  const groups: { key: string; first: Run; last: Run; n: number }[] = [];
  for (const run of runsOf(r)) {
    const key = `${runOutcome(run)}\n${runText(run)}`;
    const group = groups.at(-1);
    if (group && group.key === key && !run.refs?.taskId && !group.first.refs?.taskId) {
      group.last = run;
      group.n++;
    } else groups.push({ key, first: run, last: run, n: 1 });
  }
  const rows: RunRow[] = groups.slice(0, RUN_ROWS).map(({ first, last, n }) => {
    const [from, to] = [runWhen(last.at, now, zone), runWhen(first.at, now, zone)];
    const cut = first.status === "skipped" ? undefined : first.output?.cut;
    const taskId = first.refs?.taskId;
    const documentId = first.refs?.documentId;
    return {
      ...(taskId !== undefined ? { taskId } : {}),
      ...(documentId !== undefined ? { documentId } : {}),
      at:
        n === 1
          ? runAt(first.at, now, zone)
          : from === to
            ? `${cap(to)}, ${n} runs`
            : `${cap(from)} to ${to}, ${n} runs`,
      outcome: runOutcome(first),
      text: runText(first),
      ...(cut !== undefined ? { cut } : {}),
      found:
        first.status === "ran" &&
        !first.output?.quiet &&
        !!(first.output?.heading || first.output?.said),
      ...(first.status === "skipped" ? { skipped: true } : {}),
      ...(first.status === "failed" ? { failed: true } : {}),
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

/** How often a routine runs; its time zone only when it isn't the user's (`own`, or this Mac's). */
export function howOften(
  r: Pick<Routine, "schedule" | "cadence">,
  own?: string | null | undefined,
): string {
  const here = own ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const trigger = r.schedule?.trigger;
  if (trigger?.kind === "schedule") {
    const watching = watchingSaid(trigger);
    const zone = trigger.timezone && trigger.timezone !== here ? ` (${trigger.timezone})` : "";
    return `${scheduleSaid(trigger.cron)}${zone}${watching ? `, ${watching}` : ""}`;
  }
  if (trigger?.kind === "once") return "Once";
  // The engine's own words for a built-in brief end in its zone too.
  return eventSaid(trigger) ?? cap(r.cadence.replace(` (${here})`, ""));
}

/** The row's words for a schedule, at most 40 characters. */
export function cadenceOf(runs: string): string {
  const said = lower(runs);
  return said.length <= 40 ? said : `${said.slice(0, 39).replace(/\s+\S*$/, "")}…`;
}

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
    timeZone: timezone ?? undefined,
  });
  return `${runs} · ${schedule ? "next " : ""}${next.replace(",", "")}${schedule ? "" : `, ${clockIn(nextAt * 1000, timezone)}`}`;
}

export const PAGE_WORDS = {
  suggested: "Suggested for you",
  yours: "Your routines",
  ideas: "Ideas that fit your apps",
  own: "Atlas's own",
  ownAbout: "Built in. Atlas runs these for every meeting and morning.",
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

export const runNowLabel = (name: string) => `Run ${name} now`;

export const allOf = (n: number) => `All ${n}`;

/** A suggestion as the sentence the composer opens with when the user changes it first: when it
 * runs, then the instruction its Add saves, on one line. */
export const suggestionSentence = (s: Pick<RoutineSuggestion, "cadence" | "draft">) =>
  `${cap(s.cadence)}, ${lower((s.draft?.instruction ?? "").split(/\s+/).join(" ").trim())}`;

/** A suggestion as Atlas already reads it, so New routine opened on its words needs no reading
 * until they change; null for one with no words of its own. */
export function suggestionReading(s: RoutineSuggestion): RoutineReading | null {
  if (!s.draft?.instruction || !s.draft.schedule) return null;
  return {
    name: s.name,
    description: `${cap(s.what)}.`,
    trigger: { kind: "schedule", cron: s.draft.schedule },
    scheduleSaid: cap(s.cadence),
    task: s.draft.instruction,
  };
}

/** When a suggestion would run, before it is added, and when first: "Would run every Sunday at 6
 * pm · first tomorrow 6:00 pm", on the clock of `zone`, the user's time zone. */
export const wouldRun = (
  s: Pick<RoutineSuggestion, "cadence" | "draft">,
  now: Date,
  zone: string | null | undefined,
) =>
  `Would run ${lower(s.cadence)}${s.draft?.next ? ` · first ${nextWhen(s.draft.next, now, zone)}` : ""}`;

const COUNTS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
/** A small count in words, a larger one in figures. */
const counted = (n: number) => COUNTS[n] ?? String(n);
const routinesWord = (n: number) => (n === 1 ? "routine" : "routines");

/** The page's first line, before what the month put in play: how many of the user's routines run
 * and which runs next (the soonest next run of those on and not stuck); with none of theirs,
 * Atlas's own that are on and what it suggests. When is said on the clock of `zone`, the user's
 * time zone. */
export function summarySaid({
  mine,
  ownOn,
  suggested,
  now,
  zone,
}: {
  mine: readonly Routine[];
  ownOn: number;
  suggested: number;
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
    .sort((a, b) => (a.next ?? "").localeCompare(b.next ?? "") || a.name.localeCompare(b.name))[0];
  const all = on.length + ownOn;
  const running = !on.length
    ? "None of your routines on"
    : ownOn
      ? `${all} routines on, ${on.length} of them yours`
      : `${all} ${routinesWord(all)} on`;
  return soonest?.next
    ? `${running} · next is ${soonest.name}, ${nextWhen(soonest.next, now, zone)}`
    : running;
}
