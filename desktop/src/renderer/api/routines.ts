// The user's routines, built-in and their own, with their runs and what Atlas suggests (ported from
// old Atlas apps/desktop/src/renderer/lib/api/routines.ts).
import type {
  FinancialFigure,
  RoutineMemoryView,
  RoutineAutomation,
  RoutineEnd,
  RoutineRunResult,
  RoutineStopReason,
  RoutineStuck,
  RoutineSuggestionSubject,
  RoutineSuggestionView,
  RoutineTrigger,
  RoutineView,
} from "../../contract/generated";
import { AGAIN_IF_UNANSWERED } from "./read-again";
import type { CardWorth } from "./worth";
import {
  type Query,
  queryOptions,
  skipToken,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { IconName } from "../components/icon";
import { useReachNow } from "../store/reach";
import { dateIn, clockIn } from "../lib/time";
import { cap, lower } from "../lib/words";
import {
  RoutineRefusal,
  cronSaid,
  eventSaid,
  filtersSaid,
  routineLinkedCanvases,
  scheduleSaid,
  triggerSaid,
  useRoutinesApi,
  watchingSaid,
  zoneSaid,
} from "./engine-routines";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";

export {
  RoutineRefusal,
  cronSaid,
  eventSaid,
  filtersSaid,
  routineLinkedCanvases,
  scheduleSaid,
  triggerSaid,
  watchingSaid,
  zoneSaid,
};

export type { RoutineStopReason };

/** Optional reason and note captured when pausing or deleting a routine. */
export interface StopReasonInput {
  reason?: RoutineStopReason | null;
  note?: string | null;
}

/** Why a run was skipped: the user had it off, the month's budget, no model key, one already
 * running, Atlas still reading the user's mail, a tool it needs isn't connected, or no words for
 * it. */
export type SkipReason =
  "off" | "budget" | "noModelKey" | "alreadyRunning" | "readingMail" | "waitsOnTool" | "other";

/** References linking a routine run to its task, document, and session. */
export interface RunRefs {
  taskId?: string;
  /** The document the run wrote (a brief's), which its result opens. */
  documentId?: string;
  sessionId?: string;
}

/** Output summary carried by an executed routine run. */
export interface RunOutput {
  /** What it said, in its own words: its card's words or its result ("Read 6 new emails; none
   * needed a draft"). */
  said?: string | null;
  /** The heading the run gave its card ("3 emails worth a look"); none when it gave none. */
  heading?: string | null;
  /** `said` is only the start of its words, as far as its row shows them closed; the row reads
   * the rest when it opens (`RoutinesApi.runWords`). */
  cut?: boolean;
  /** It checked and found nothing new, so it stayed quiet. */
  quiet?: boolean;
  /** How many things it made. */
  made?: number;
}

/** Why a routine run was skipped and which connector it waits on. */
export interface RunSkip {
  reason?: SkipReason | null;
  /** The tool it waits on, in a few words ("a CRM"), when it was skipped for want of one. */
  tool?: string | null;
  /** The Connectors shelf that tool is on ("crm"). */
  shelf?: string | null;
}

/** A skipped routine run. */
export interface SkippedRun {
  status: "skipped";
  /** When it was skipped (ISO). */
  at: string;
  refs?: RunRefs;
  /** Why it was skipped, in its own words. */
  said?: string | null;
  skip: RunSkip;
}

/** A routine run that started, is waiting, or finished. */
export interface ExecutedRun {
  status: "ran" | "failed" | "ready" | "running" | "waiting" | "stopped";
  /** When it finished or started (ISO). */
  at: string;
  refs?: RunRefs;
  output?: RunOutput;
}

/** One run a routine started or skipped. */
export type Run = SkippedRun | ExecutedRun;

/** Schedule, automation, and end-date configuration of a routine. */
export interface RoutineSchedule {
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
}

/** Editable instruction, revision, and memory snapshot of a routine. */
export interface RoutineEditing {
  /** The full instruction Atlas runs on each occurrence, inspectable and editable in the window. */
  instruction?: string;
  revision?: number;
  memory?: RoutineMemoryView;
}

/** Summary of a live Canvas updated by a routine (structural until wire contract ships). */
export interface LinkedCanvas {
  canvasId: string;
  fileId: string;
  title: string;
  lastUpdatedAt?: number | null;
}

/** Display placement and icon metadata for a routine. */
export interface RoutineDisplay {
  /** The work area it serves, as the engine says; none for one it hasn't placed. */
  area?: RoutineView["area"];
  /** A built-in's mark. */
  icon?: IconName | null;
  /** Canvases this routine maintains or feeds. */
  linkedCanvases?: readonly LinkedCanvas[];
}

export interface Routine {
  id: string;
  name: string;
  /** What it does, said to the user (its description, which Edit starts from); empty until
   * Atlas has written one. */
  does: string;
  /** How often it runs, as its row says it: "every weekday at 5 pm". */
  cadence: string;
  /** Built into Atlas, rather than one of the user's own. */
  builtIn: boolean;
  /** Draft: it works and drafts. Off: it reads nothing. */
  on: boolean;
  /** Runs without surfacing normal Home cards; errors and approvals still alert. */
  muted: boolean;
  /** Structured reason recorded when paused or deleted. */
  stopReason: RoutineStopReason | null;
  /** Optional free-text note recorded when paused or deleted. */
  stopNote: string | null;
  /** Total executed runs recorded for this routine. */
  runCount: number;
  /** Total failed runs recorded for this routine. */
  failureCount: number;
  /** Optional deterministic shell pre-check script on a scheduled routine. */
  checkScript: string | null;
  /** When it runs next (ISO); null when it is off or runs on no clock (after meetings). */
  next: string | null;
  /** A run the user started is going. */
  running: boolean;
  /** Why it is stuck and its one fix, while it is: no run starts until the user fixes it. */
  stuck?: RoutineStuck | null;
  /** Its work keeps runs of its own; false for one whose work rides another's, which can't be run
   * on its own either. */
  hasRuns: boolean;
  /** This week's runs, newest first. */
  runs: Run[];
  /** `runs` lists only its newest run and any still going, with the times it was skipped; the rest
   * are read as it opens (`useRoutineRuns`). */
  runsLeftOut: boolean;
  /** What its drafts that went out this month put in play, one figure per book and currency
   * (the engine's count: each deal once), largest first; empty or missing for a routine whose
   * work is Answer (a brief, a summary). */
  worth?: readonly CardWorth[];
  schedule?: RoutineSchedule;
  editing?: RoutineEditing;
  display?: RoutineDisplay;
}

export interface RoutinesRead {
  routines: Routine[];
  /** What every routine's drafts that went out this month put in play together, as the engine
   * counts it: each deal once, routines switched off since included. */
  worth?: readonly CardWorth[];
  /** Atlas couldn't read the week's runs, so none are listed. */
  runsUnread?: boolean;
}

/** Custom-routine draft fields on a suggestion that creates a new routine. */
export interface RoutineSuggestionDraft {
  /** The instruction its Add saves, which Change it first opens with; none for one that switches
   * a built-in back on, whose words aren't the user's to change. */
  instruction?: string | null;
  /** Its five-field cron, in the user's time zone. */
  schedule?: string | null;
  /** When it would first run, added now (ISO). */
  next?: string | null;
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
  /** The built-in routine Add switches back on, rather than adding one of the user's own. */
  turnsOn?: string | null;
  /** The people or companies its evidence names, most relevant first, three at most. */
  subjects?: readonly RoutineSuggestionSubject[];
  /** What is at stake: the largest open deal behind the evidence; none when no deal is. */
  figure?: FinancialFigure | null;
  /** Custom routine draft details when not switching on a built-in routine. */
  draft?: RoutineSuggestionDraft;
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
  /** Why it can't be created yet, in the user's words. */
  problem?: string | null;
}

/** Identity and revision metadata when saving changes to an existing routine. */
export interface RoutineToEdit {
  id: string;
  /** The edited routine's revision as the sheet read it: a routine changed since isn't
   * overwritten. */
  revision?: number;
  /** Whether the edited routine is on: an edit keeps it on or off as it is. */
  on?: boolean;
  /** Keep remembered progress when editing the instruction without changing watched triggers. */
  preserveMemory?: boolean;
}

/** A routine of the user's own to save, new or changed (`editing`). */
export interface RoutineToSave {
  editing?: RoutineToEdit;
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

export interface RoutinesApi {
  /** The user's routines and the built-in ones, with this week's runs, or each one's newest
   * (`Routine.runsLeftOut`). */
  routines(): Promise<RoutinesRead>;
  /** All of one routine's latest runs, newest first; absent where the list carries them. */
  routineRuns?(routineId: string): Promise<Run[]>;
  /** What one run said, whole, as its row says it once open: a run whose listed words are only
   * their start (`Run.cut`); absent where every run's words come whole. */
  runWords?(routineId: string, taskId: string): Promise<string>;
  /** Draft or Off. */
  setRoutineOn(id: string, on: boolean, stop?: StopReasonInput): Promise<void>;
  /** Mute or unmute normal Home delivery without pausing runs. */
  setRoutineMuted?(id: string, muted: boolean): Promise<void>;
  /** Fixes a stuck routine: its answer to the question it asked, or its fix made (Try again);
   * it runs once. False when it was no longer stuck that way. */
  fixRoutine?(id: string, answer?: string): Promise<boolean>;
  stopRoutine?(id: string): Promise<void>;
  /** Deletes one of the user's own routines; `restoreRoutine` is its Undo. */
  deleteRoutine(id: string, stop?: StopReasonInput): Promise<void>;
  restoreRoutine(id: string): Promise<void>;
  /** Runs it once now, never beside a run already going; `dryRun` runs read-only without
   * side effects. */
  runRoutine(id: string, options?: { dryRun?: boolean }): Promise<RunAnswer>;
  /** Clears the routine's remembered progress and baseline snapshot. */
  resetRoutineMemory?(id: string): Promise<void>;
  /** A routine said in a sentence, as Atlas reads it; with `routineId`, as the change to that
   * saved routine (Edit), which Atlas reads against the instruction it keeps for it. */
  readRoutine(sentence: string, routineId?: string): Promise<RoutineReading>;
  /** Saves a routine of the user's own; null once Atlas has it, else what Atlas answered. */
  saveRoutine(routine: RoutineToSave): Promise<string | null>;
  /** The routines Atlas suggests; none from an Atlas that suggests none. */
  routineSuggestions(): Promise<RoutineSuggestion[]>;
  /** The routines to start from, with whether the apps each needs are connected. */
  routineTemplates?(): Promise<RoutineTemplate[]>;
  /** Makes a suggestion a routine of the user's own, as it was suggested or as they changed it
   * first; a refusal is a RoutineRefusal in Atlas's words. */
  addSuggestion(id: string, changed?: SuggestionChanges): Promise<void>;
  /** Atlas won't suggest it again for 30 days; `restoreSuggestion` is its Undo. */
  dismissSuggestion(id: string): Promise<void>;
  restoreSuggestion(id: string): Promise<void>;
}

/** What a routine that can't run again says in place of "off". */
export const ENDED_WORDS: Record<RoutineEnd, { word: string; line: string }> = {
  finished: { word: "Finished", line: "Finished: it ran its one time" },
  ended: { word: "Ended", line: "Ended: this goal is over" },
};

/** The routines' reads, for what changes them to read again. */
export const ROUTINES_KEY = ["routines"] as const;
export const SUGGESTIONS_KEY = ["routine-suggestions"] as const;
export const TEMPLATES_KEY = ["routine-templates"] as const;

const landing = (runs: readonly { status: string }[]): boolean =>
  runs.some((run) => run.status === "ready" || run.status === "running");

const RECHECK_MS = 5 * 60_000;
const RUNNING_RECHECK_MS = 4_000;
const recheck = (runs: readonly { status: string }[] | undefined): number | false =>
  !runs ? false : landing(runs) ? RUNNING_RECHECK_MS : RECHECK_MS;

/** The routines, read again while the page is open (more often while a run the user started is
 * going), or only when an engine that follows them says they changed. */
export function useRoutines() {
  const open = useReachNow() === "open";
  return useQuery({ ...routinesQuery(useRoutinesApi()), enabled: open });
}

export const routinesQuery = (sources: Pick<RoutinesApi, "routines">) =>
  queryOptions({
    queryKey: ROUTINES_KEY,
    queryFn: () => sources.routines(),
    ...followed(
      "routines",
      ({ state }: Query<RoutinesRead, Error, RoutinesRead, typeof ROUTINES_KEY>) =>
        recheck(state.data?.routines.flatMap((r) => r.runs)),
    ),
  });

const HISTORIES_KEY = ["routine-runs"] as const;

/** One routine's whole answer, asked for after the list `listedAt` landed, so it is never older
 * than the list beside it: a list read again asks for it again. */
const runsQuery = (read: RoutinesApi["routineRuns"], routineId = "", listedAt = 0) =>
  queryOptions({
    queryKey: [...HISTORIES_KEY, routineId, listedAt],
    queryFn: read ? () => read(routineId) : skipToken,
    staleTime: Infinity,
    gcTime: RECHECK_MS,
    ...AGAIN_IF_UNANSWERED,
  });

const MOST_AHEAD = 3;

/** Reads the runs a routine's list left out as the pointer or the keyboard reaches it, so they are
 * there once it opens; a sweep over many routines reads only a few at once. */
export function useRoutineRunsAhead(): (r: Routine) => void {
  const { routineRuns } = useRoutinesApi();
  const queries = useQueryClient();
  return (r) => {
    if (!r.runsLeftOut || !routineRuns) return;
    if (queries.isFetching({ queryKey: HISTORIES_KEY }) >= MOST_AHEAD) return;
    const listedAt = queries.getQueryState(ROUTINES_KEY)?.dataUpdatedAt;
    const ahead = runsQuery(routineRuns, r.id, listedAt);
    void queries.prefetchQuery(ahead).then(() => {
      // A failed one goes, or it would be read again with every other on reconnecting.
      if (queries.getQueryState(ahead.queryKey)?.status === "error")
        queries.removeQueries({ queryKey: ahead.queryKey, exact: true, type: "inactive" });
    });
  };
}

const UNFINISHED: ReadonlySet<Run["status"]> = new Set(["ready", "running", "waiting"]);

/** Whether runs read before the list are older than it: it names the newest run and every one
 * still going. */
function behind(kept: readonly Run[], listed: readonly Run[]): boolean {
  const lacks = (runs: readonly Run[], run: Run) =>
    !runs.some((other) => other.refs?.taskId === run.refs?.taskId);
  return (
    listed.some((run) => run.status !== "skipped" && lacks(kept, run)) ||
    kept.some((run) => UNFINISHED.has(run.status) && lacks(listed, run))
  );
}

/** An open routine's runs: the list's own when it left none out, else the routine's whole answer.
 * Until that comes, the runs it was listed with, and those of its last answer. */
export function useRoutineRuns(r: Routine | undefined) {
  const { routineRuns } = useRoutinesApi();
  const queries = useQueryClient();
  const { dataUpdatedAt } = useRoutines();
  const asks = !!r?.runsLeftOut && !!routineRuns;
  const read = useQuery(runsQuery(asks ? routineRuns : undefined, r?.id, dataUpdatedAt));
  const listed = r?.runs ?? [];
  const retry = () => void read.refetch();
  if (!asks || read.data)
    return { runs: read.data ?? listed, reading: false, failed: false, retry };
  const last = queries
    .getQueriesData<Run[]>({ queryKey: [...HISTORIES_KEY, r.id] })
    .flatMap(([, runs]) => (runs ? [runs] : []))
    .at(-1);
  const ids = new Set(listed.map((run) => run.refs?.taskId));
  const newest = listed.findIndex((run) => run.status !== "skipped");
  return {
    // A time it was skipped shows in its place among the runs, so an older one waits for them.
    runs: last
      ? [...listed, ...last.filter((run) => !ids.has(run.refs?.taskId))].sort((a, b) =>
          b.at.localeCompare(a.at),
        )
      : listed.filter((run, at) => run.status !== "skipped" || at < newest),
    reading: !read.isError && (!last || behind(last, listed)),
    failed: read.isError,
    retry,
  };
}

/** A run's whole words once its row is `open`, for a row whose words came cut
 * (`RoutinesApi.runWords`), else the words it has; `reading` while the rest is on its way. */
export function useRunWords(
  routineId: string,
  run: { taskId?: string; text: string; cut?: boolean },
  open: boolean,
) {
  const { runWords } = useRoutinesApi();
  const { taskId, text } = run;
  const queryFn =
    open && run.cut && taskId && runWords ? () => runWords(routineId, taskId) : skipToken;
  const asks = queryFn !== skipToken;
  const read = useQuery({
    queryKey: ["routine-run-words", routineId, taskId, text],
    queryFn,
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
  return useQuery(routineSuggestionsQuery(useRoutinesApi()));
}

export const routineSuggestionsQuery = (sources: Pick<RoutinesApi, "routineSuggestions">) =>
  queryOptions({
    queryKey: SUGGESTIONS_KEY,
    queryFn: () => sources.routineSuggestions(),
    ...kept,
  });

/** The templates Atlas lists; none from an Atlas that lists none. */
export function useRoutineTemplates() {
  return useQuery(routineTemplatesQuery(useRoutinesApi()));
}

export const routineTemplatesQuery = (sources: Pick<RoutinesApi, "routineTemplates">) =>
  queryOptions({
    queryKey: TEMPLATES_KEY,
    queryFn: async () => (await sources.routineTemplates?.()) ?? [],
    ...kept,
  });

/** A routine's end date in words ("Oct 31, 2026"), on the clock of `zone` when given, else this
 * computer's; null for one that doesn't end. */
export function endsSaid(endsAt: number | null | undefined, zone?: string | null): string | null {
  return endsAt == null
    ? null
    : dateIn(endsAt * 1000, zone, {
        month: "short",
        day: "numeric",
        year: "numeric",
      });
}

export function sentenceOf(r: Pick<Routine, "cadence" | "does" | "schedule">): string {
  const sentence = r.does ? `${cap(r.cadence)}, ${lower(r.does)}` : cap(r.cadence);
  const endsAt = r.schedule?.endsAt;
  if (endsAt == null) return sentence;
  const end = dateIn(endsAt * 1000, r.schedule?.timezone, { dateStyle: "long" });
  const time = clockIn(endsAt * 1000, r.schedule?.timezone);
  return `${sentence.replace(/[.\s]+$/, "")}. Stop on ${end} at ${time}.`;
}
