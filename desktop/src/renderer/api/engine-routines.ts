// Routines views backed by persisted engine schedules and actual task outcomes (with what each
// routine's cards that went out this month are worth), and the routines the engine suggests from
// what it found in the rep's work.
import { answerOf } from "../../shared/engine-client";
import { EngineError, type EngineClient } from "../../shared/engine-client";
import type { Reads } from "./source-map";
import {
  type Routine,
  RoutineRefusal,
  type RoutineSuggestion,
  eventSaid,
  triggerSaid,
} from "./routines";
import { monthWorths } from "./engine-worth";
import { isBrief } from "./executions";
import type {
  RoutineReadResult,
  RoutineRunWords,
  RoutineSuggestionView,
  RoutineView,
  TaskView,
} from "../../contract/generated";
import { waitWords } from "../lib/wait-words";

/** What a run said, for its row: its card's words (`delivered`) or its result, a brief's first
 * line in words (never its Markdown: the brief itself opens from its card), what it waits on, or
 * nothing (its row names its status: the bare status here read "Running: running"). */
export function runWords(routineId: string, run: TaskView, delivered?: string): string {
  const said = delivered || run.result;
  if (!said) return run.status === "waiting" ? waitWords(run.wait_reason) : "";
  return rowWords(routineId, said);
}

/** What a run said as its row says it: a brief's first line in words, else all of it. */
function rowWords(routineId: string, said: string): string {
  if (!isBrief(routineId)) return said;
  const first = said.split("\n").find((line) => line.trim()) ?? "";
  return first
    .replace(/^[#>*\-\s]+/, "")
    .replace(/[*_`]/g, "")
    .trim();
}

/** Whether the run's words as listed are only their start, the rest read when its row opens: a
 * brief's row says only its first line, whole once a line break follows it. */
const cutWords = (routineId: string, words?: RoutineRunWords): boolean =>
  !!words?.cut && !(isBrief(routineId) && words.text?.includes("\n"));

/** Atlas's own routines in the rep's words: their saved instruction is written for the model
 * (and names a skill, which the app never shows: ADR 2026-10-12), and they have no description. */
const BUILT_IN_DOES: Record<string, string> = {
  "brief:morning": "What needs you, each morning.",
  "brief:pre": "A brief on your meetings, before they start.",
  "brief:post": "A write-up of the meetings you record, once they're over.",
};

/** What the engine answered; a refusal comes back as a RoutineRefusal in the engine's own words,
 * a connection that failed before an answer as it came. */
async function inWords<T>(sent: Promise<T>): Promise<T> {
  try {
    return await sent;
  } catch (error) {
    if (error instanceof EngineError && error.code !== null)
      throw new RoutineRefusal(error.message);
    throw error;
  }
}

/** A routine as the Routines page shows it, from the engine's view of it. */
function routineOf(r: RoutineView): Routine {
  return {
    id: r.id,
    automation: r.automation,
    ended: r.ended,
    trigger: r.trigger,
    endsAt: r.ends_at,
    timezone: r.timezone,
    revision: r.revision,
    memory: r.memory,
    name: r.name,
    area: r.area ?? null,
    // The user's words for it, never the instruction Atlas keeps for its runs.
    does: BUILT_IN_DOES[r.id] ?? r.description ?? "",
    cadence: r.cadence ?? triggerSaid(r.trigger),
    builtIn: r.built_in ?? false,
    on: r.enabled,
    next: r.next_at == null ? null : new Date(r.next_at * 1000).toISOString(),
    running: (r.runs ?? []).some((t) => t.status === "running"),
    stuck: r.stuck ?? null,
    hasRuns: true,
    worth: monthWorths(r.worth),
    runs: [
      ...(r.runs ?? []).map((t) => ({
        taskId: t.id,
        documentId: r.documents?.[t.id],
        sessionId: t.session_id,
        at: new Date(t.created_at * 1000).toISOString(),
        status: t.status === "completed" ? ("ran" as const) : t.status,
        quiet: r.checks?.find((check) => check.task_id === t.id)?.outcome === "quiet",
        heading: r.run_words?.[t.id]?.heading ?? null,
        said: runWords(r.id, t, r.run_words?.[t.id]?.text),
        cut: cutWords(r.id, r.run_words?.[t.id]),
      })),
      ...(r.skipped ?? []).map((skip) => ({
        at: new Date(skip.at * 1000).toISOString(),
        status: "skipped" as const,
        said: skip.reason,
      })),
    ].sort((a, b) => b.at.localeCompare(a.at)),
  };
}

/** A routine Atlas suggests, as the page shows it. */
const suggestionOf = (s: RoutineSuggestionView): RoutineSuggestion => ({
  id: s.id,
  area: s.area,
  name: s.name,
  what: s.what,
  cadence: s.cadence,
  evidence: s.evidence,
  turnsOn: s.turns_on ?? null,
  subjects: s.subjects ?? [],
  figure: s.figure ?? null,
  instruction: s.instruction ?? null,
  schedule: s.schedule ?? null,
  next: s.next_at == null ? null : new Date(s.next_at * 1000).toISOString(),
});

/** A sentence as Atlas read it into a routine, for New routine. */
function readingOf(result: RoutineReadResult) {
  return {
    name: result.name,
    description: result.description,
    task: result.task,
    trigger: result.trigger ?? null,
    scheduleSaid: result.schedule_said ?? (eventSaid(result.trigger) || null),
    endsAt: result.ends_at ?? null,
    problem: result.problem,
  };
}

export function engineRoutines(engine: EngineClient): Reads<"routines"> {
  return {
    routines: async () => {
      // Each run's words once, in `run_words` (its result is the same words again), and of a
      // finished run's only as far as its row shows them closed (`runWords` reads the rest).
      const listed = await engine.requestNewer(
        "routine.list",
        { run_results: false, run_words: "start" },
        {},
      );
      return {
        routines: listed.routines.map(routineOf),
        worth: monthWorths(listed.worth),
      };
    },
    runWords: async (routineId, taskId) => {
      const { words } = await engine.request("routine.run_words", {
        routine_id: routineId,
        task_id: taskId,
      });
      return rowWords(routineId, words.text ?? "");
    },
    readRoutine: async (sentence, routineId) =>
      readingOf(await engine.request("routine.read", { sentence, routine_id: routineId ?? null })),
    // Save saves it at once: the user's click is the ask, and no yes follows
    // (docs/adr/2026-10-29-routines-save-without-a-yes.md). A refusal is the engine's reason.
    saveRoutine: async (draft) => {
      const trigger = draft.trigger;
      try {
        await inWords(
          engine.once("routine.save", {
            id: draft.id,
            expected_revision: draft.revision,
            name: draft.name,
            instruction: draft.task,
            description: draft.description || null,
            trigger,
            ends_at: draft.endsAt ?? null,
            // An edit keeps the routine on or off; a new one starts as the engine decides (a
            // webhook's off until its signed test arrives, `routine_triggers.starts_on`).
            enabled: draft.id ? (draft.on ?? null) : null,
          }),
        );
      } catch (refused) {
        if (refused instanceof RoutineRefusal) return refused.message;
        throw refused;
      }
      return null;
    },
    runRoutine: async (id) => {
      const result = await inWords(engine.once("routine.run", { routine_id: id }).then(answerOf));
      if (result.status === "nothing")
        return {
          nothing: result.said ?? "There's nothing for it to run on now.",
          connect: result.connect ?? null,
        };
      return result.status;
    },
    setRoutineOn: async (id, enabled) => {
      if (
        !(await inWords(engine.once("routine.set", { routine_id: id, enabled }).then(answerOf)))
          .accepted
      )
        throw new RoutineRefusal("That routine was deleted, so nothing changed.");
    },
    fixRoutine: async (id, answer) =>
      (
        await inWords(
          engine.once("routine.fix", { routine_id: id, answer: answer ?? null }).then(answerOf),
        )
      ).accepted,
    stopRoutine: async (id) => {
      if (!(await inWords(engine.once("routine.stop", { routine_id: id }).then(answerOf))).accepted)
        throw new RoutineRefusal("That routine was deleted, so there is nothing to stop.");
    },
    deleteRoutine: async (id) => {
      if (!(await engine.once("routine.delete", { routine_id: id }).then(answerOf)).accepted)
        throw new Error("Atlas could not delete the routine.");
    },
    restoreRoutine: async (id) => {
      if (!(await engine.once("routine.restore", { routine_id: id }).then(answerOf)).accepted)
        throw new Error("Atlas could not restore the routine.");
    },
    routineSuggestions: async () =>
      (await engine.request("routine.suggestions", {})).suggestions.map(suggestionOf),
    upcomingRuns: async (days) => {
      const answer = await engine.request("routine.upcoming", { days });
      const iso = (at: number) => new Date(at * 1000).toISOString();
      const first = answer.days.flatMap((day) => day.runs).find((r) => r.kind === "routine");
      return {
        timezone: answer.timezone,
        days: answer.days.map((day) => ({
          date: day.date,
          runs: day.runs.map((r) => ({
            key: `${r.routine_id} ${r.at} ${r.meeting?.id ?? ""}`,
            name: r.kind === "pre_meeting" && r.meeting ? `Brief: ${r.meeting.title}` : r.name,
            at: iso(r.at),
          })),
          more: (day.more_of ?? []).flatMap(
            (id) => day.runs.find((r) => r.routine_id === id)?.name ?? [],
          ),
        })),
        calendarUnread: answer.calendar_unread ?? false,
        next: first ? { name: first.name, at: iso(first.at) } : null,
      };
    },
    routineTemplates: async () =>
      (await engine.request("routine.templates", {})).templates.map((t) => ({
        id: t.id,
        name: t.name,
        description: t.description,
        sentence: t.instruction,
        fits: t.fits,
        uses: t.uses ?? null,
        suggestion: t.suggestion ? suggestionOf(t.suggestion) : null,
        doneBy: t.done_by ?? null,
      })),
    addSuggestion: async (id, changed) => {
      await inWords(
        engine.once("routine.suggestion_add", {
          suggestion_id: id,
          ...(changed && {
            name: changed.name,
            instruction: changed.instruction,
            description: changed.description || null,
            trigger: changed.trigger,
          }),
        }),
      );
    },
    dismissSuggestion: async (id) => {
      if (
        !(await engine.once("routine.suggestion_dismiss", { suggestion_id: id }).then(answerOf))
          .accepted
      )
        throw new Error("Atlas could not dismiss the suggestion.");
    },
    restoreSuggestion: async (id) => {
      if (
        !(await engine.once("routine.suggestion_restore", { suggestion_id: id }).then(answerOf))
          .accepted
      )
        throw new Error("Atlas could not bring the suggestion back.");
    },
  };
}
