// The Routines page's sources the engine serves: schedules, run outcomes, worth and suggestions.
import { answerOf, EngineError, type EngineClient } from "../../shared/engine-client";
import { clockWords } from "../../shared/clock-words";
import type {
  RoutineReadResult,
  RoutineRunWords,
  RoutineSuggestionView,
  RoutineTrigger,
  RoutineView,
  RoutineWatch,
  TaskView,
} from "../../contract/generated";
import { waitWords } from "../lib/wait-words";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { monthWorths } from "./engine-worth";
import { isBrief } from "./executions";
import type {
  LinkedCanvas,
  Routine,
  Run,
  RoutinesApi,
  RoutineSuggestion,
  StopReasonInput,
} from "./routines";

/** Atlas refused a change to a routine, saying why in its own words (the engine's reason); any
 * other failure leaves it unknown whether the change landed. */
export class RoutineRefusal extends Error {}

/** The zone a routine keeps, in the user's words: the place they named, else their own. */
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

/** A routine's five-field schedule in words ("Every Friday at 4 pm", "Every weekday at 8 am"); null
 * when it isn't one of those. */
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

/** A schedule as the user reads it: in words, or "On its own schedule" for one Atlas can't say. */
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

type WatchOfKind = { [W in RoutineWatch as W["kind"]]: W };

const WATCH_SAID: {
  [K in keyof WatchOfKind]: (watch: WatchOfKind[K]) => string;
} = {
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

export function runWords(routineId: string, run: TaskView, delivered?: string): string {
  const said = delivered || run.result;
  if (!said) return run.status === "waiting" ? waitWords(run.wait_reason) : "";
  return rowWords(routineId, said);
}

function rowWords(routineId: string, said: string): string {
  if (!isBrief(routineId)) return said;
  const first = said.split("\n").find((line) => line.trim()) ?? "";
  return first
    .replace(/^[#>*\-\s]+/, "")
    .replace(/[*_`]/g, "")
    .trim();
}

const cutWords = (routineId: string, words?: RoutineRunWords): boolean =>
  !!words?.cut && !(isBrief(routineId) && words.text?.includes("\n"));

// The built-ins' words for the user; their instruction is the model's
// (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md).
const BUILT_IN_DOES: Record<string, string> = {
  "brief:morning": "What needs you, each morning.",
  "brief:pre": "A brief on your meetings, before they start.",
  "brief:post": "A write-up of the meetings you record, once they're over.",
};

async function inWords<T>(sent: Promise<T>): Promise<T> {
  try {
    return await sent;
  } catch (error) {
    if (error instanceof EngineError && error.code !== null)
      throw new RoutineRefusal(error.message);
    throw error;
  }
}

/** Returns any live Canvases maintained or updated by a routine. */
export function routineLinkedCanvases(r: Routine): readonly LinkedCanvas[] {
  return r.display?.linkedCanvases ?? [];
}

function parseLinkedCanvas(raw: unknown): LinkedCanvas | null {
  if (!raw || typeof raw !== "object") return null;
  const canvasId: unknown = Reflect.get(raw, "canvas_id");
  const fileId: unknown = Reflect.get(raw, "file_id");
  const title: unknown = Reflect.get(raw, "title");
  if (typeof canvasId !== "string" || !canvasId) return null;
  if (typeof fileId !== "string" || !fileId) return null;
  if (typeof title !== "string" || !title) return null;
  const rawUpdated: unknown = Reflect.get(raw, "last_updated_at");
  const lastUpdatedAt = typeof rawUpdated === "number" ? rawUpdated : null;
  return { canvasId, fileId, title, lastUpdatedAt };
}

function linkedCanvasesOf(r: RoutineView): LinkedCanvas[] {
  const raw: unknown = Reflect.get(r, "linked_canvases");
  if (!Array.isArray(raw)) return [];
  return raw.map(parseLinkedCanvas).filter((item): item is LinkedCanvas => item !== null);
}

/** The runs a routine's answer carries and the times it was skipped, newest first. */
function runsOf(r: RoutineView): Run[] {
  return [
    ...(r.runs ?? []).map((t) => {
      const documentId = r.documents?.[t.id];
      return {
        refs: {
          taskId: t.id,
          ...(documentId !== undefined ? { documentId } : {}),
          sessionId: t.session_id,
        },
        at: new Date(t.created_at * 1000).toISOString(),
        status: t.status === "completed" ? ("ran" as const) : t.status,
        output: {
          quiet: r.checks?.find((check) => check.task_id === t.id)?.outcome === "quiet",
          heading: r.run_words?.[t.id]?.heading ?? null,
          said: runWords(r.id, t, r.run_words?.[t.id]?.text),
          cut: cutWords(r.id, r.run_words?.[t.id]),
        },
      };
    }),
    ...(r.skipped ?? []).map((skip) => ({
      at: new Date(skip.at * 1000).toISOString(),
      status: "skipped" as const,
      said: skip.reason,
      skip: {},
    })),
  ].sort((a, b) => b.at.localeCompare(a.at));
}

function routineOf(r: RoutineView): Routine {
  const linkedCanvases = linkedCanvasesOf(r);
  return {
    id: r.id,
    name: r.name,
    does: BUILT_IN_DOES[r.id] ?? r.description ?? "",
    cadence: r.cadence ?? triggerSaid(r.trigger),
    builtIn: r.built_in ?? false,
    on: r.enabled,
    muted: r.muted ?? false,
    stopReason: r.stop_reason ?? null,
    stopNote: r.stop_note ?? null,
    runCount: r.run_count ?? 0,
    failureCount: r.failure_count ?? 0,
    checkScript: r.trigger?.kind === "schedule" ? (r.trigger.check_script ?? null) : null,
    next: r.next_at == null ? null : new Date(r.next_at * 1000).toISOString(),
    running: (r.runs ?? []).some((t) => t.status === "running"),
    stuck: r.stuck ?? null,
    hasRuns: true,
    worth: monthWorths(r.worth),
    display: {
      area: r.area ?? null,
      ...(linkedCanvases.length ? { linkedCanvases } : {}),
    },
    schedule: {
      ...(r.automation !== undefined ? { automation: r.automation } : {}),
      ...(r.ended !== undefined ? { ended: r.ended } : {}),
      trigger: r.trigger,
      ...(r.ends_at !== undefined ? { endsAt: r.ends_at } : {}),
      timezone: r.timezone,
    },
    editing: {
      instruction: r.instruction,
      ...(r.revision !== undefined ? { revision: r.revision } : {}),
      ...(r.memory !== undefined ? { memory: r.memory } : {}),
    },
    runs: runsOf(r),
    runsLeftOut: r.runs_left_out ?? false,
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
  draft: {
    instruction: s.instruction ?? null,
    schedule: s.schedule ?? null,
    next: s.next_at == null ? null : new Date(s.next_at * 1000).toISOString(),
  },
});

function readingOf(result: RoutineReadResult) {
  return {
    name: result.name,
    description: result.description,
    task: result.task,
    trigger: result.trigger ?? null,
    scheduleSaid: result.schedule_said ?? (eventSaid(result.trigger) || null),
    endsAt: result.ends_at ?? null,
    ...(result.problem !== undefined ? { problem: result.problem } : {}),
  };
}

type RoutineSources = RoutinesApi;

/** What each run is asked with: its words once, and only their start. */
export const RUNS_LIGHT = { run_results: false, run_words: "start" } as const;

export function engineRoutines(engine: EngineClient): RoutineSources {
  return {
    routines: async () => {
      const listed = await engine.requestNewer(
        "routine.list",
        { ...RUNS_LIGHT, runs: "newest" },
        RUNS_LIGHT,
      );
      return {
        routines: listed.routines.map(routineOf),
        worth: monthWorths(listed.worth),
      };
    },
    routineRuns: async (routineId) => {
      const { routines } = await engine.requestNewer(
        "routine.list",
        { ...RUNS_LIGHT, routine_id: routineId },
        RUNS_LIGHT,
      );
      return routines.filter((r) => r.id === routineId).flatMap(runsOf);
    },
    runWords: async (routineId, taskId) => {
      const { words } = await engine.request("routine.run_words", {
        routine_id: routineId,
        task_id: taskId,
      });
      return rowWords(routineId, words.text ?? "");
    },
    readRoutine: async (sentence, routineId) =>
      readingOf(
        await engine.request("routine.read", {
          sentence,
          routine_id: routineId ?? null,
        }),
      ),
    // Saved at once: the user's click is the ask
    // (docs/adr/2026-10-29-routines-save-without-a-yes.md).
    saveRoutine: async (draft) => {
      const trigger = draft.trigger;
      try {
        await inWords(
          engine.once("routine.save", {
            ...(draft.editing?.id !== undefined ? { id: draft.editing.id } : {}),
            ...(draft.editing?.revision !== undefined
              ? { expected_revision: draft.editing.revision }
              : {}),
            name: draft.name,
            instruction: draft.task,
            description: draft.description || null,
            trigger,
            ends_at: draft.endsAt ?? null,
            enabled: draft.editing ? (draft.editing.on ?? null) : null,
            preserve_memory: draft.editing?.preserveMemory ?? false,
          }),
        );
      } catch (refused) {
        if (refused instanceof RoutineRefusal) return refused.message;
        throw refused;
      }
      return null;
    },
    runRoutine: async (id, options) => {
      const result = await inWords(
        engine
          .once("routine.run", {
            routine_id: id,
            dry_run: options?.dryRun ?? false,
          })
          .then(answerOf),
      );
      if (result.status === "nothing")
        return {
          nothing: result.said ?? "There's nothing for it to run on now.",
          connect: result.connect ?? null,
        };
      return result.status;
    },
    resetRoutineMemory: async (id) => {
      if (
        !(await inWords(engine.once("routine.reset_memory", { routine_id: id }).then(answerOf)))
          .accepted
      )
        throw new RoutineRefusal("That routine was deleted, so nothing changed.");
    },
    setRoutineOn: async (id, enabled, stop?: StopReasonInput) => {
      if (
        !(
          await inWords(
            engine
              .once("routine.set", {
                routine_id: id,
                enabled,
                ...(stop?.reason ? { stop_reason: stop.reason } : {}),
                ...(stop?.note ? { stop_note: stop.note } : {}),
              })
              .then(answerOf),
          )
        ).accepted
      )
        throw new RoutineRefusal("That routine was deleted, so nothing changed.");
    },
    setRoutineMuted: async (id, muted) => {
      await inWords(engine.once("routine.mute", { routine_id: id, muted }));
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
    deleteRoutine: async (id, stop?: StopReasonInput) => {
      if (
        !(
          await engine
            .once("routine.delete", {
              routine_id: id,
              ...(stop?.reason ? { stop_reason: stop.reason } : {}),
              ...(stop?.note ? { stop_note: stop.note } : {}),
            })
            .then(answerOf)
        ).accepted
      )
        throw new Error("Atlas could not delete the routine.");
    },
    restoreRoutine: async (id) => {
      if (!(await engine.once("routine.restore", { routine_id: id }).then(answerOf)).accepted)
        throw new Error("Atlas could not restore the routine.");
    },
    routineSuggestions: async () =>
      (await engine.request("routine.suggestions", {})).suggestions.map(suggestionOf),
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

export const routinesApi = defineEngineApi<RoutinesApi>("routines", engineRoutines);

export function useRoutinesApi(): RoutinesApi {
  return useEngineApi(routinesApi);
}
