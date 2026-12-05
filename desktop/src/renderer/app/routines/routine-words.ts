// Routines in words: when runs happen, a card's last run, its runs this week, and how often it
// runs.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/RoutinesModel.ts and
// RoutinesSentence.ts.
import type { RoutineTrigger } from "../../../contract/generated";
import {
  type Routine,
  type Run,
  type SkipReason,
  endsSaid,
  eventSaid,
  scheduleSaid,
  watchingSaid,
} from "../../api/routines";
import { clockOf, daysFrom, monthDayOf, nextWhenOf, weekdayOf } from "../../lib/time";
import { cap, lower } from "../../lib/words";

export const READS_NOTHING = "off, reads nothing";

export function runWhen(iso: string, now: Date): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const ago = -daysFrom(at.getTime(), now.getTime());
  if (ago === 0) return clockOf(at);
  if (ago === 1) return `yesterday ${clockOf(at)}`;
  if (ago < 7) return `${weekdayOf(at)} ${clockOf(at)}`;
  return monthDayOf(at);
}

export function nextWhen(iso: string, now: Date): string {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? "" : nextWhenOf(at, now);
}

const SKIP_WHY: Partial<Record<SkipReason, string>> = {
  budget: "over this month's budget",
  noModelKey: "no model key is set",
  alreadyRunning: "it was already running",
  readingMail: "still reading your mail",
};

const counts = (run: Run) => !(run.status === "skipped" && run.skipped === "off");

const runsOf = (r: Routine) => (r.hasRuns ? r.runs.filter(counts) : []);

export function waitsOn(r: Routine): string | null {
  const last = runsOf(r)[0];
  return last?.status === "skipped" && last.skipped === "waitsOnTool" ? (last.tool ?? null) : null;
}

export function waitsOnShelf(r: Routine): string | null {
  const last = runsOf(r)[0];
  return waitsOn(r) ? (last?.shelf ?? null) : null;
}

const inRow = (text: string) => text.replace(/[.\s]+$/, "");

export const plainLine = (text: string) =>
  text
    .split("\n")
    .map((line) => line.replace(/^[#>*\-\s]+/, "").trim())
    .filter(Boolean)
    .join(" ")
    .replace(/[*_`]/g, "");

export function dayClock(iso: string, now: Date): string {
  const when = runWhen(iso, now);
  return /^\d/.test(when) ? `today ${when}` : when;
}

export function runAt(iso: string, now: Date): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const ago = -daysFrom(at.getTime(), now.getTime());
  const day =
    ago === 0
      ? "Today"
      : ago === 1
        ? "Yesterday"
        : ago < 7
          ? at.toLocaleDateString("en-US", { weekday: "long" })
          : monthDayOf(at);
  return `${day}, ${clockOf(at)}`;
}

/** A run's short outcome, from what the run itself recorded; "" when it gave no heading. */
export function runOutcome(run: Run): string {
  switch (run.status) {
    case "ready":
      return "Queued";
    case "running":
      return "Running now";
    case "waiting":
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

const runsOwnOutcome = (run: Run) =>
  (run.status === "ran" && !run.quiet && !!run.heading?.trim()) ||
  (run.status === "waiting" && !!run.said?.trim());

function runText(run: Run): string {
  if (run.status === "failed") return "It tries again on its next run.";
  if (run.status === "waiting") return "";
  if (run.status === "skipped") {
    if (run.skipped === "waitsOnTool") return "";
    return run.said || SKIP_WHY[run.skipped ?? "other"] || "";
  }
  return run.said?.trim() ?? "";
}

/** A card's last-run line; null when it hasn't run, or while it is stuck. */
export function lastRunWords(r: Routine, now: Date): string | null {
  const last = runsOf(r)[0];
  if (!last || r.stuck) return null;
  const tool = waitsOn(r);
  if (tool) return `waits on ${tool}`;
  const lead = `${r.name}:`.toLowerCase();
  const own = plainLine(runText(last));
  const said = own.toLowerCase().startsWith(lead) ? own.slice(lead.length).trim() : own;
  const outcome = runOutcome(last);
  const words = !outcome ? said : runsOwnOutcome(last) ? outcome : lower(outcome);
  return `last run ${dayClock(last.at, now)}${words ? ` · ${inRow(words)}` : ""}`;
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
  book?: "grow" | "save" | null;
}

export function runRows(r: Routine, now: Date): RunRow[] {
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
    const [from, to] = [runWhen(last.at, now), runWhen(first.at, now)];
    return {
      taskId: first.taskId,
      documentId: first.documentId,
      at:
        n === 1
          ? runAt(first.at, now)
          : from === to
            ? `${cap(to)}, ${n} runs`
            : `${cap(from)} to ${to}, ${n} runs`,
      outcome: runOutcome(first),
      text: runText(first),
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
      at: `Back to ${runWhen(oldest.at, now)}`,
      outcome: `${n} earlier ${n === 1 ? "run" : "runs"} this week`,
      text: "",
      found: false,
    });
  }
  return rows;
}

export function howOften(r: Pick<Routine, "trigger" | "cadence">): string {
  const trigger = r.trigger;
  if (trigger?.kind === "schedule") {
    const watching = watchingSaid(trigger);
    return `${scheduleSaid(trigger.cron)}${trigger.timezone ? ` (${trigger.timezone})` : ""}${watching ? `, ${watching}` : ""}`;
  }
  if (trigger?.kind === "once") return "Once";
  return eventSaid(trigger) ?? cap(r.cadence);
}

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
