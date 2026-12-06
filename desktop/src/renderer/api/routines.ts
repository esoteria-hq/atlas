// The rep's routines (old Atlas apps/desktop/src/renderer/lib/api/routines.ts and job-runs.ts, and
// views/atlas/RoutinesModel.ts `Routine`): their own and the ones built into Atlas, each with its
// switch (Off or Draft; a routine never sends), when it runs next and this week's runs; what Atlas
// suggests; and a routine said in a sentence, as Atlas reads it. View models shaped like what the
// Routines page shows.
import type {
  FinancialFigure,
  RoutineMemoryView,
  RoutineAutomation,
  RoutineEnd,
  RoutineRunResult,
  RoutineStuck,
  RoutineSuggestionSubject,
  RoutineSuggestionView,
  RoutineTrigger,
  RoutineView,
  RoutineWatch,
} from "../../contract/generated";
import { clockWords } from "../../shared/clock-words";
import type { Worth } from "./worth";
import { type Query, queryOptions, skipToken, useQuery } from "@tanstack/react-query";
import type { RunRow } from "../app/routines/routine-words";
import type { IconName } from "../components/icon";
import { dateIn } from "../lib/time";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

/** Why a run was skipped: the rep had it off, the month's budget, no model key, one already
 * running, Atlas still reading the rep's mail, a tool it needs isn't connected, or a reason Atlas
 * has no words for. */
export type SkipReason =
  "off" | "budget" | "noModelKey" | "alreadyRunning" | "readingMail" | "waitsOnTool" | "other";

/** One run a routine started. */
export interface Run {
  taskId?: string;
  /** The document the run wrote (a brief's), which its result opens. */
  documentId?: string;
  sessionId?: string;
  /** When it finished, or was skipped (ISO). */
  at: string;
  status: "ran" | "failed" | "skipped" | "ready" | "running" | "waiting" | "stopped";
  /** What it said, in its own words: its card's words or its result ("Read 6 new emails; none
   * needed a draft"), or why it was skipped. */
  said?: string | null;
  /** The heading the run gave its card ("3 emails worth a look"); none when it gave none. */
  heading?: string | null;
  /** `said` is only the start of its words, as far as its row shows them closed; the row reads
   * the rest when it opens (`AtlasSources.runWords`). */
  cut?: boolean;
  /** It checked and found nothing new, so it stayed quiet. */
  quiet?: boolean;
  /** How many things it made. */
  made?: number;
  skipped?: SkipReason | null;
  /** The tool it waits on, in a few words ("a CRM"), when it was skipped for want of one. */
  tool?: string | null;
  /** The Connectors shelf that tool is on ("crm"). */
  shelf?: string | null;
  /** The book of the money what it found carries, when it carries any. The engine does not send
   * it yet (a run's TaskView has no worth), so a find is drawn in ink until it does. */
  book?: "grow" | "save" | null;
}

export interface Routine {
  automation?: RoutineAutomation | null;
  /** Why switching it on can't make it run again: a one-off that ran is finished, a goal that
   * stopped, expired or completed is ended. */
  ended?: RoutineEnd | null;
  /** When it runs: a schedule (with the pages and feeds it watches), a one-off time or an app
   * event; none for a built-in, whose `cadence` says when. */
  trigger?: RoutineTrigger | null;
  /** When it stops (Unix seconds); none when it doesn't end. */
  endsAt?: number | null;
  /** The clock the engine currently uses, including when the trigger follows the user. */
  timezone?: string;
  memory?: RoutineMemoryView;
  revision?: number;
  id: string;
  name: string;
  /** What it does, said to the user (its description, which Edit starts from); empty until
   * Atlas has written one. Never the instruction Atlas keeps for its runs, which the app never
   * shows. */
  does: string;
  /** How often it runs, as its row says it: "every weekday at 5 pm". */
  cadence: string;
  /** The work area it serves, as the engine says; none for one it hasn't placed. */
  area?: RoutineView["area"];
  /** Built into Atlas, rather than one of the rep's own. */
  builtIn: boolean;
  /** A built-in's mark. */
  icon?: IconName | null;
  /** Draft: it works and drafts. Off: it reads nothing. */
  on: boolean;
  /** When it runs next (ISO); null when it is off or runs on no clock (after meetings). */
  next: string | null;
  /** A run the rep started is going. */
  running: boolean;
  /** Why it is stuck and its one fix, while it is: no run starts until the user fixes it. */
  stuck?: RoutineStuck | null;
  /** Its work keeps runs of its own; false for one whose work rides another's, which can't be run
   * on its own either. */
  hasRuns: boolean;
  /** This week's runs, newest first. */
  runs: Run[];
  /** What its drafts that went out this month put in play, one figure per book and currency
   * (the engine's count: each deal once), largest first; empty or missing for a routine whose
   * work is Answer (a brief, a summary). */
  worth?: readonly Worth[];
}

export interface RoutinesRead {
  routines: Routine[];
  /** What every routine's drafts that went out this month put in play together, as the engine
   * counts it: each deal once, routines switched off since included. */
  worth?: readonly Worth[];
  /** Atlas couldn't read the week's runs, so none are listed. */
  runsUnread?: boolean;
}

/** A routine Atlas suggests, from something it saw. */
export interface RoutineSuggestion {
  id: string;
  /** The work area whose page offers it, as the engine says. */
  area?: RoutineSuggestionView["area"] | null;
  name: string;
  what: string;
  cadence: string;
  /** What Atlas saw that earned the suggestion, in its own words. */
  evidence: string;
  /** The built-in routine Add switches back on, rather than adding one of the rep's own. */
  turnsOn?: string | null;
  /** The people or companies its evidence names, most relevant first, three at most. */
  subjects?: readonly RoutineSuggestionSubject[];
  /** What is at stake: the largest open deal behind the evidence; none when no deal is. */
  figure?: FinancialFigure | null;
  /** The instruction its Add saves, which Change it first opens with; none for one that switches
   * a built-in back on, whose words aren't the user's to change. */
  instruction?: string | null;
  /** Its five-field cron, in the user's time zone. */
  schedule?: string | null;
  /** When it would first run, added now (ISO). */
  next?: string | null;
}

/** A routine to start from, as Atlas lists them for the say box's + menu and chips, New routine's
 * Templates and Ideas that fit your apps. */
export interface RoutineTemplate {
  id: string;
  name: string;
  /** When it runs and what you get, in under three lines. */
  description: string;
  /** The sentence New routine opens with, when it runs said in front. */
  sentence: string;
  /** Every app it needs is connected. */
  fits: boolean;
  /** The apps it uses in the user's words ("Calendar, Gmail"); null when it needs none. */
  uses: string | null;
  /** Atlas's suggestion of the same work, while its evidence holds. */
  suggestion: RoutineSuggestion | null;
  /** Atlas's own routine that does this work ("brief:pre"), which while on leaves it out of the
   * ideas; absent when none does. */
  doneBy?: string | null;
}

/** One run to come: whose (a pre-meeting brief by its meeting), and when (ISO). */
export interface UpcomingRun {
  key: string;
  name: string;
  at: string;
}

/** What runs in the user's next days, as Atlas lists them: the user's routines, each morning
 * brief and each pre-meeting brief, under the user's day ("2026-10-12"). */
export interface Upcoming {
  /** The user's time zone, whose days and clock these are; absent from an Atlas that doesn't
   * say, when this computer's stand in. */
  timezone?: string | null;
  days: {
    date: string;
    runs: UpcomingRun[];
    /** The routines that run more often that day than its runs list, by name. */
    more?: string[];
  }[];
  /** Pre-meeting briefs are on and Atlas couldn't read the calendar, so none are listed. */
  calendarUnread: boolean;
  /** The first run of the user's own routines. */
  next: { name: string; at: string } | null;
}

/** A suggestion as the user changed it first in New routine: what Add saves in its place. */
export interface SuggestionChanges {
  name: string;
  instruction: string;
  description: string;
  trigger: RoutineTrigger;
}

/** A routine said in a sentence, as Atlas read it: its name and what it does, when it runs (and
 * that in words), its instruction (the sentence without its when) and its end date. Reading it
 * never creates or schedules anything. */
export interface RoutineReading {
  name: string;
  description: string;
  /** When it runs as Atlas keeps it; null when the sentence didn't say. */
  trigger: RoutineTrigger | null;
  /** When it runs in words: "Every weekday at 8 am". */
  scheduleSaid: string | null;
  task: string;
  /** When it stops (Unix seconds); null when the sentence gave no end. */
  endsAt?: number | null;
  /** Why it can't be created yet, in the rep's words. */
  problem?: string | null;
}

/** A routine of the rep's own to save, new or changed (`id`). */
export interface RoutineToSave {
  id?: string;
  /** The edited routine's revision as the sheet read it: a routine changed since isn't
   * overwritten. */
  revision?: number;
  /** Whether the edited routine is on: an edit keeps it on or off as it is. */
  on?: boolean;
  name: string;
  task: string;
  description: string;
  trigger: RoutineTrigger;
  endsAt?: number | null;
  /** When it runs, in the row's words. */
  cadence: string;
  /** The suggestion it was changed from: saving adds that suggestion in these words. */
  suggestion?: string;
}

/** What Run it now did: started, one already going, the routine is off, Atlas has too much
 * queued to start it, this run had already been started, or nothing for it to run on (a built-in
 * brief with no meeting to prepare or write up), the last in Atlas's sentence. */
export type RunAnswer =
  | Exclude<RoutineRunResult["status"], "nothing">
  /** Nothing to run on, in Atlas's sentence, and the connector to connect when that is why. */
  | { nothing: string; connect?: string | null };

/** Atlas refused a change to a routine, saying why in its own words (the engine's reason); any
 * other failure leaves it unknown whether the change landed. */
export class RoutineRefusal extends Error {}

/** What a routine that can't run again says in place of "off". */
export const ENDED_WORDS: Record<RoutineEnd, { word: string; line: string }> = {
  finished: { word: "Finished", line: "Finished: it ran its one time" },
  ended: { word: "Ended", line: "Ended: this goal is over" },
};

/** The routines' reads, for what changes them to read again. */
export const ROUTINES_KEY = ["routines"] as const;
export const SUGGESTIONS_KEY = ["routine-suggestions"] as const;
export const TEMPLATES_KEY = ["routine-templates"] as const;
export const UPCOMING_KEY = ["routine-upcoming"] as const;
/** How far ahead Coming up looks. */
const UPCOMING_DAYS = 7;

/** Whether a run is queued or going, so the page looks for it to land: live 2026-11-03 a Run
 * now's row read "queued" until the user left the page and came back. */
const landing = (runs: readonly { status: string }[]): boolean =>
  runs.some((run) => run.status === "ready" || run.status === "running");

/** How often the routines are read again: about as often as the busiest of them runs. */
const RECHECK_MS = 5 * 60_000;
/** While a run the rep started is going, the page looks for it to land this often. */
const RUNNING_RECHECK_MS = 4_000;

/** The routines, read again while the page is open (more often while a run the rep started is
 * going), or, from an engine that follows them, only when it says they changed; a first read that
 * failed waits for Try again or for Atlas to be back. */
export function useRoutines() {
  return useQuery(routinesQuery(useSources()));
}

export const routinesQuery = (sources: Pick<AtlasSources, "routines">) =>
  queryOptions({
    queryKey: ROUTINES_KEY,
    queryFn: () => sources.routines(),
    ...followed(
      "routines",
      ({ state }: Query<RoutinesRead, Error, RoutinesRead, typeof ROUTINES_KEY>) =>
        !state.data
          ? false
          : state.data.routines.some((r) => landing(r.runs))
            ? RUNNING_RECHECK_MS
            : RECHECK_MS,
    ),
  });

/** A run's whole words once its row is `open`, for a row whose words came cut
 * (`AtlasSources.runWords`), else the words it has; `reading` while the rest is on its way. */
export function useRunWords(
  routineId: string,
  run: Pick<RunRow, "taskId" | "text" | "cut">,
  open: boolean,
) {
  const { runWords } = useSources();
  const { taskId, text } = run;
  const queryFn =
    open && run.cut && taskId && runWords ? () => runWords(routineId, taskId) : skipToken;
  const asks = queryFn !== skipToken;
  const read = useQuery({
    queryKey: ["routine-run-words", routineId, taskId, text],
    queryFn,
    // A finished run's words don't change; new words listed are a new key.
    staleTime: Infinity,
  });
  return {
    text: read.data ?? text,
    reading: asks && read.isPending,
    failed: read.isError,
    retry: () => void read.refetch(),
  };
}

export function useRoutineSuggestions() {
  return useQuery(routineSuggestionsQuery(useSources()));
}

export const routineSuggestionsQuery = (sources: Pick<AtlasSources, "routineSuggestions">) =>
  queryOptions({
    queryKey: SUGGESTIONS_KEY,
    queryFn: () => sources.routineSuggestions(),
    ...kept,
  });

/** What runs in the next seven days, read again when Atlas says it changed (a meeting on the
 * calendar, a routine, the brief settings); null from an Atlas that lists none. */
export function useUpcoming() {
  return useQuery(upcomingQuery(useSources()));
}

/** The user's time zone, as the runs to come are listed in it: Routines says every day and time
 * Atlas gives in it, so its lines agree with Coming up. Undefined until read, when this
 * computer's clock stands in. */
export function useRoutinesZone(): string | null | undefined {
  return useUpcoming().data?.timezone;
}

export const upcomingQuery = (sources: Pick<AtlasSources, "upcomingRuns">) =>
  queryOptions({
    queryKey: UPCOMING_KEY,
    queryFn: async () => (await sources.upcomingRuns?.(UPCOMING_DAYS)) ?? null,
    ...followed("upcoming", RECHECK_MS),
  });

/** The templates Atlas lists; none from an Atlas that lists none. */
export function useRoutineTemplates() {
  return useQuery(routineTemplatesQuery(useSources()));
}

export const routineTemplatesQuery = (sources: Pick<AtlasSources, "routineTemplates">) =>
  queryOptions({
    queryKey: TEMPLATES_KEY,
    queryFn: async () => (await sources.routineTemplates?.()) ?? [],
    ...kept,
  });

/** The zone a routine keeps, in the rep's words: the place they named, else their own. */
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** "Monday", "weekday", "Monday and Thursday", "Monday, Wednesday and Friday"; null for a day
 * field it can't say plainly. */
function daysSaid(field: string): string | null {
  if (field === "*" || field === "0-6" || field === "1-7") return "day";
  if (field === "1-5" || field === "MON-FRI") return "weekday";
  const days: number[] = [];
  for (const part of field.split(",")) {
    const range = /^(\d)-(\d)$/.exec(part);
    if (range) {
      for (let d = Number(range[1]); d <= Number(range[2]); d++) days.push(d % 7);
    } else if (/^\d$/.test(part)) days.push(Number(part) % 7);
    else return null;
  }
  const named = [...new Set(days)]
    .sort((a, b) => ((a + 6) % 7) - ((b + 6) % 7))
    .flatMap((d) => DAYS[d] ?? []);
  return named.length ? listSaid(named, "and") : null;
}

/** A routine's five-field schedule in words: "Every Friday at 4 pm", "Every weekday at 8 am",
 * "Every day at 9:30 am", "On the 1st of each month at 9 am"; null when it isn't one of those
 * (a rep never reads the clock's code). */
export function cronSaid(cron: string): string | null {
  const [minute = "", hour = "", dom = "", month = "", dow = "", ...more] = cron
    .trim()
    .split(/\s+/);
  if (more.length || !dow) return null;
  if (/^\d+$/.test(minute) && hour === "*" && dom === "*" && month === "*" && dow === "*")
    return Number(minute) === 0 ? "Every hour" : `Every hour at ${Number(minute)} past`;
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour) || month !== "*") return null;
  const at = clockWords(Number(hour), Number(minute));
  if (dom === "*") {
    const days = daysSaid(dow.toUpperCase());
    return days ? `Every ${days} at ${at}` : null;
  }
  if (/^\d+$/.test(dom) && dow === "*") {
    const n = Number(dom);
    const th =
      n % 10 === 1 && n !== 11
        ? "st"
        : n % 10 === 2 && n !== 12
          ? "nd"
          : n % 10 === 3 && n !== 13
            ? "rd"
            : "th";
    return `On the ${n}${th} of each month at ${at}`;
  }
  return null;
}

/** A schedule as the rep reads it: in words, or "On its own schedule" for one Atlas can't say. */
export const scheduleSaid = (cron: string) => cronSaid(cron) ?? "On its own schedule";

export function zoneSaid(timezone: string | null | undefined): string {
  return timezone ?? "your time zone, wherever you are";
}

/** What starts a routine an app event or GitHub starts, in the user's words, with who and what an
 * email or Slack routine waits for ("On a source change, from Kofi or acme.com, about “the field
 * visit”") and the pull request or Repository GitHub's events are in ("On GitHub, pull request
 * #12 in acme/site"); undefined for a timed one. */
export function eventSaid(trigger: RoutineTrigger | null | undefined): string | undefined {
  if (trigger?.kind === "github") {
    return trigger.pr
      ? `On GitHub, pull request #${trigger.pr} in ${trigger.repo}`
      : `On GitHub events in ${trigger.repo}`;
  }
  if (trigger?.kind !== "event") return undefined;
  if (trigger.source === "custom.webhook") return "On a verified webhook";
  const filters = filtersSaid(trigger).map(({ term, value }) => `${term.toLowerCase()} ${value}`);
  return ["On a source change", ...filters].join(", ");
}

/** An email or Slack routine's filters in words, each only when set: From "Kofi or acme.com",
 * About "“the field visit”"; none for any other trigger. */
export function filtersSaid(
  trigger: RoutineTrigger | null | undefined,
): { term: "From" | "About"; value: string }[] {
  if (trigger?.kind !== "event") return [];
  const from = trigger.sent_by ?? [];
  return [
    ...(from.length ? [{ term: "From" as const, value: listSaid(from, "or") }] : []),
    ...(trigger.about ? [{ term: "About" as const, value: `“${trigger.about}”` }] : []),
  ];
}

/** Names as a sentence lists them: "A", "A or B", "A, B and C". */
function listSaid(names: readonly string[], last: "and" | "or"): string {
  return names.length > 1
    ? `${names.slice(0, -1).join(", ")} ${last} ${names.at(-1)}`
    : names.join("");
}

/** Each kind of watch, by its `kind`. */
type WatchOfKind = { [W in RoutineWatch as W["kind"]]: W };

/** What a schedule watches, as its row names it, for each kind of watch. */
const WATCH_SAID: { [K in keyof WatchOfKind]: (watch: WatchOfKind[K]) => string } = {
  page: (watch) => watch.url.replace(/^https:\/\//, ""),
  feed: () => "a feed",
  hacker_news: (watch) => `Hacker News (${watch.value})`,
  mail: (watch) =>
    watch.sent_by?.length ? `mail from ${listSaid(watch.sent_by, "or")}` : "new mail",
  web: (watch) => `the web for “${watch.query}”`,
};

function watchSaid<K extends keyof WatchOfKind>(kind: K, watch: WatchOfKind[K]): string {
  return WATCH_SAID[kind](watch);
}

/** The pages, feeds, mailboxes and web topics a schedule watches, as "watching
 * acme.com/pricing and a feed"; empty for one that watches none. */
export function watchingSaid(trigger: RoutineTrigger | null | undefined): string {
  if (trigger?.kind !== "schedule" || !trigger.watches?.length) return "";
  const named = trigger.watches.map((watch) => watchSaid(watch.kind, watch));
  return `watching ${listSaid(named, "and")}`;
}

/** When a routine runs, as its row says it: "Every Friday at 4 pm (your time zone, wherever you
 * are)", with what it watches; "On a source change" or "Once" for the others. */
export function triggerSaid(trigger: RoutineTrigger | null | undefined): string {
  if (trigger?.kind === "schedule") {
    const watching = watchingSaid(trigger);
    return `${scheduleSaid(trigger.cron)} (${zoneSaid(trigger.timezone)})${watching ? `, ${watching}` : ""}`;
  }
  return eventSaid(trigger) ?? "Once";
}

/** A routine's end date in words ("Oct 31, 2026"), on the clock of `zone` when given, else this
 * computer's; null for one that doesn't end. */
export function endsSaid(endsAt: number | null | undefined, zone?: string | null): string | null {
  return endsAt == null
    ? null
    : dateIn(endsAt * 1000, zone, { month: "short", day: "numeric", year: "numeric" });
}
