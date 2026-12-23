// The fake engine's durable work: tasks, executions, routines, Routine cards and suggestions.
import {
  RPC_ERROR_CODES,
  type ApprovalCard,
  type AttachedCard,
  type ChatQuestionAnswer,
  type TaskAnswerParams,
  type ExecutionCard,
  type MonthFigure,
  type RoutineEnd,
  type RoutineRunResult,
  type RoutineSuggestionView,
  type RoutineTemplateView,
  type RoutineView,
  type TaskTodoItemView,
  type TaskView,
} from "../../src/contract/generated";
import { briefRunNow } from "./fake-brief-run-now";
import type { Handler } from "./fake-approval-cards-engine";
import { FakeCardAttention } from "./fake-card-attention";
import { listedDiscussion, listedRuns, wholeWords } from "./fake-first-reads";
import type { FakeEngine } from "./fake-engine";
import type { FakeMeetingEngine } from "./fake-meeting-engine";
import type { FakeSocket } from "./fake-socket";
import { listTasks } from "./fake-task-reads";

const ENDED_REFUSALS: Record<RoutineEnd, string> = {
  ended: "This routine has ended. Give it a new end date or goal before switching it on.",
  finished: "Reschedule this completed one-off routine before enabling it.",
};

function endOf(r: RoutineView): RoutineEnd | null {
  if (["stopped", "expired", "completed"].includes(r.automation?.state ?? "")) return "ended";
  return !r.built_in &&
    r.trigger?.kind !== "schedule" &&
    r.trigger?.kind !== "event" &&
    r.next_at === null &&
    r.automation?.state !== "paused"
    ? "finished"
    : null;
}

export class FakeTaskEngine {
  /** `approvals`: the approval cards as the engine keeps them now, which a card's reviews read;
   * `calendar`: the meetings and recordings a built-in brief's Run it now reads. */
  constructor(
    private readonly approvals: ReadonlyMap<string, ApprovalCard>,
    private readonly calendar: FakeMeetingEngine,
  ) {}

  readonly executions = new Map<string, ExecutionCard>();

  attachToChat(executionId: string, sessionId: string): AttachedCard | null {
    const work = this.executions.get(executionId);
    if (!work) return null;
    this.executions.set(work.id, { ...work, chat_session_id: sessionId });
    const summary =
      work.communication ??
      (work.origin.kind === "routine" && work.task.status === "completed"
        ? (work.task.result ?? "")
        : "");
    return {
      execution_id: work.id,
      title: work.title,
      ...(work.about !== undefined ? { about: work.about } : {}),
      summary,
      your_move: work.your_move ?? "",
    };
  }

  unlinkChat(sessionId: string): void {
    for (const [id, card] of this.executions)
      if (card.chat_session_id === sessionId)
        this.executions.set(id, { ...card, chat_session_id: null });
  }
  readonly routines = new Map<string, RoutineView>();
  /** The routines whose Routine cards each conversation shows, by session id, as `routine.cards`
   * answers: Atlas saved or changed them there. */
  readonly routineCards = new Map<string, string[]>();

  /** A routine Atlas saved in a conversation: kept, and shown there as its Routine card. */
  savedIn(sessionId: string, routine: RoutineView) {
    this.routines.set(routine.id, routine);
    this.routineCards.set(sessionId, [...(this.routineCards.get(sessionId) ?? []), routine.id]);
  }
  /** routine.list's total: what every routine's cards that went out this month are worth, as the
   * engine counts it (each deal once). */
  routinesWorth: MonthFigure[] = [];
  /** What Run now answers for a routine that is on (one that is off answers "off"). */
  runStatus: RoutineRunResult["status"] = "started";
  /** The routines Atlas suggests, in order; a dismissed one leaves until restored. */
  suggestions: RoutineSuggestionView[] = [];
  private readonly dismissed = new Map<string, RoutineSuggestionView>();
  /** The routines to start from, in order. */
  templates: RoutineTemplateView[] = [];
  readonly tasks = new Map<string, TaskView>();
  readonly todoItems = new Map<string, TaskTodoItemView[]>();

  /** The chats' answered questions as `task.answered` reads them, oldest first. */
  readonly answeredQuestions: { session: string; answered: ChatQuestionAnswer }[] = [];

  /** Keep the question `task` waits on, as `questions` reads it, answered with `params`, as the
   * engine keeps a chat's: each answer, else the words as the one answer. */
  keepAnswer(
    task: TaskView,
    params: TaskAnswerParams,
    socket: FakeSocket,
    questions: Handler<"task.questions">,
  ): void {
    questions(
      { task_id: task.id },
      {
        socket,
        refuse: () => {},
        answer: ({ question_id, questions: asked }) => {
          if (!question_id || !asked.length) return;
          this.answeredQuestions.push({
            session: task.session_id,
            answered: {
              task_id: task.id,
              question_id,
              questions: asked,
              answers: params.answers?.length ? params.answers : [params.text],
              answered_at: Date.now() / 1000,
            },
          });
        },
      },
    );
  }

  /** The methods about tasks, executions and routines, answered as the engine answers them. */
  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "task.questions"
    | "task.answer"
    | "task.answered"
    | "task.delete"
    | "task.resolve"
    | "execution.list"
    | "execution.get"
    | "execution.ask"
    | "routine.cards"
    | "routine.list"
    | "routine.run_words"
    | "routine.read"
    | "routine.save"
    | "routine.run"
    | "routine.set"
    | "routine.mute"
    | "routine.fix"
    | "routine.stop"
    | "routine.delete"
    | "routine.restore"
    | "routine.reset_memory"
    | "routine.suggestions"
    | "routine.upcoming"
    | "routine.suggestion_add"
    | "routine.suggestion_dismiss"
    | "routine.suggestion_restore"
    | "routine.templates"
    | "task.list"
    | "task.todos"
    | "task.continue"
    | "task.stop"
    | "task.go_on_at_reset"
  > = {
    "task.questions": (_params, { answer }) => answer({ questions: [] }),
    "task.answered": ({ session_id }, { answer }) =>
      answer({
        answered: this.answeredQuestions.flatMap(({ session, answered }) =>
          session === session_id ? [answered] : [],
        ),
      }),
    "task.answer": ({ task_id }, { answer }) => {
      const task = this.tasks.get(task_id);
      if (task) task.status = "ready";
      answer({ accepted: !!task });
    },
    "task.delete": ({ task_id }, { answer }) => {
      const selected = this.tasks.get(task_id);
      for (const [id, task] of this.tasks)
        if (id === task_id || task.parent_id === task_id) this.tasks.delete(id);
      answer({ accepted: !!selected });
    },
    "task.resolve": ({ task_id, call_id, receipt }, { answer }) => {
      const task = this.tasks.get(task_id);
      const step = task?.steps?.find((s) => s.call_id === call_id);
      if (task && step && task.wait_reason === "reconciliation") {
        step.status = "completed";
        step.summary = receipt;
        task.wait_reason = "resolved";
        answer({ accepted: true });
      } else answer({ accepted: false });
    },
    "execution.list": ({ set_aside, discussion, followups }, { answer }) =>
      answer({
        cards: [...this.executions.values()]
          .filter(
            (card) =>
              card.disposition.kind !== "dismissed" &&
              (set_aside ? FakeCardAttention.aside(card) : !FakeCardAttention.aside(card)),
          )
          .map((card) =>
            listedDiscussion(this.asListed(card), {
              ...(discussion !== undefined ? { discussion } : {}),
              ...(followups !== undefined ? { followups } : {}),
            }),
          ),
      }),
    "execution.get": ({ task_id }, { answer, refuse }) => {
      const card = this.executions.get(task_id);
      if (card) answer({ card: this.asListed(card) });
      else refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "No such execution" });
    },
    "execution.ask": ({ task_id }, { answer }) =>
      answer({ task_id: `followup-${task_id}`, session_id: `discussion-${task_id}` }),
    "routine.cards": ({ session_id }, { answer }) =>
      answer({
        routines: (this.routineCards.get(session_id) ?? []).flatMap((id) => {
          const routine = this.routines.get(id);
          return routine ? [{ ...routine, ended: endOf(routine) }] : [];
        }),
      }),
    "routine.list": ({ run_results, run_words, teammate_id }, { answer }) =>
      answer({
        routines: [...this.routines.values()]
          .filter((r) => teammate_id == null || r.teammate_id === teammate_id)
          .map((r) =>
            listedRuns(
              { ...r, ended: endOf(r) },
              {
                ...(run_results !== undefined ? { run_results } : {}),
                ...(run_words !== undefined ? { run_words } : {}),
              },
            ),
          ),
        worth: this.routinesWorth,
      }),
    "routine.run_words": ({ routine_id, task_id }, { answer, refuse }) => {
      const routine = this.routines.get(routine_id);
      const words = routine && wholeWords(routine)[task_id];
      if (words) answer({ words });
      else refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "That run is no longer kept." });
    },
    "routine.read": (_params, { refuse }) =>
      refuse({ code: RPC_ERROR_CODES.UNAVAILABLE, message: "No routine reading scripted." }),
    "routine.save": (params, { answer }) => {
      const existing = params.id ? this.routines.get(params.id) : undefined;
      const routine = {
        id: params.id ?? `routine-${this.routines.size}`,
        name: params.name,
        teammate_id: params.teammate_id ?? existing?.teammate_id ?? null,
        instruction: params.instruction,
        trigger: params.trigger,
        ends_at: params.ends_at ?? null,
        timezone:
          (params.trigger.kind === "schedule" || params.trigger.kind === "once"
            ? params.trigger.timezone
            : null) ?? "UTC",
        enabled: params.enabled ?? true,
        next_at: params.trigger.kind === "once" ? params.trigger.at : null,
        runs: [],
        skipped: [],
      };
      this.routines.set(routine.id, routine);
      answer({ routine });
    },
    "routine.run": ({ routine_id }, { answer, refuse }) => {
      if (routine_id.startsWith("brief:")) {
        const ran = briefRunNow(this.calendar, routine_id);
        if ("refusal" in ran)
          return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: ran.refusal });
        return answer(ran.result);
      }
      answer({
        status: this.routines.get(routine_id)?.enabled === false ? "off" : this.runStatus,
        task_id: null,
      });
    },
    "routine.fix": ({ routine_id, answer: said }, { answer }) => {
      const routine = this.routines.get(routine_id);
      const stuck = routine?.stuck;
      if (!routine || !stuck || (said != null) !== (stuck.fix === "answer"))
        return answer({ accepted: false });
      this.routines.set(routine_id, { ...routine, stuck: null });
      answer({ accepted: true });
    },
    "routine.stop": ({ routine_id }, { answer }) => {
      const routine = this.routines.get(routine_id);
      if (!routine) return answer({ accepted: false });
      this.routines.set(routine_id, {
        ...routine,
        enabled: false,
        next_at: null,
        automation: routine.automation ? { ...routine.automation, state: "stopped" } : null,
      });
      answer({ accepted: true });
    },
    "routine.set": ({ routine_id, enabled, stop_reason, stop_note }, { answer, refuse }) => {
      const routine = this.routines.get(routine_id);
      const end = routine && enabled ? endOf(routine) : null;
      if (end)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: ENDED_REFUSALS[end] });
      if (routine && enabled != null) {
        routine.enabled = enabled;
        routine.stop_reason = enabled ? null : (stop_reason ?? null);
        routine.stop_note = enabled ? null : (stop_note ?? null);
      }
      answer({ accepted: !!routine });
    },
    "routine.mute": ({ routine_id, muted }, { answer, refuse }) => {
      const routine = this.routines.get(routine_id);
      if (!routine || muted == null)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "That routine no longer exists.",
        });
      routine.muted = muted;
      answer(routine);
    },
    "routine.delete": ({ routine_id }, { answer }) =>
      answer({ accepted: this.routines.delete(routine_id) }),
    "routine.restore": (_params, { answer }) => answer({ accepted: false }),
    "routine.reset_memory": ({ routine_id }, { answer }) =>
      answer({ accepted: this.routines.has(routine_id) }),
    "routine.suggestions": (_params, { answer }) => answer({ suggestions: this.suggestions }),
    "routine.upcoming": (_params, { answer }) => answer({ timezone: "UTC", days: [] }),
    "routine.suggestion_add": ({ suggestion_id }, { answer, refuse }) => {
      const offer = this.suggestions.find((s) => s.id === suggestion_id);
      if (!offer) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Not suggested" });
      this.suggestions = this.suggestions.filter((s) => s.id !== suggestion_id);
      const routine: RoutineView = {
        id: offer.turns_on ?? `routine-${suggestion_id}`,
        name: offer.name,
        instruction: offer.what,
        trigger: offer.turns_on ? null : { kind: "schedule", cron: "0 9 * * 1" },
        timezone: "UTC",
        built_in: !!offer.turns_on,
        enabled: true,
        next_at: offer.turns_on ? null : 1800000000,
        runs: [],
        skipped: [],
      };
      this.routines.set(routine.id, routine);
      answer({ routine });
    },
    "routine.suggestion_dismiss": ({ suggestion_id }, { answer }) => {
      const offer = this.suggestions.find((s) => s.id === suggestion_id);
      if (offer) this.dismissed.set(suggestion_id, offer);
      this.suggestions = this.suggestions.filter((s) => s.id !== suggestion_id);
      answer({ accepted: true });
    },
    "routine.suggestion_restore": ({ suggestion_id }, { answer }) => {
      const back = this.dismissed.get(suggestion_id);
      if (back) this.suggestions = [...this.suggestions, back];
      this.dismissed.delete(suggestion_id);
      answer({ accepted: true });
    },
    "routine.templates": (_params, { answer }) => answer({ templates: this.templates }),
    "task.list": ({ session_id, latest, hand_overs, task_id }, { answer }) =>
      answer({
        tasks: listTasks(this.tasks, {
          ...(session_id !== undefined ? { sessionId: session_id } : {}),
          ...(latest !== undefined ? { latest } : {}),
          ...(hand_overs !== undefined ? { handOvers: hand_overs } : {}),
          ...(task_id !== undefined ? { taskId: task_id } : {}),
        }).map((t) => structuredClone(t)),
      }),
    "task.todos": ({ task_id, offset = 0, limit = 50 }, { answer }) => {
      const state = this.tasks.get(task_id)?.todos;
      const items = this.todoItems.get(task_id) ?? state?.items ?? [];
      answer({
        offset,
        revision: state?.revision ?? 0,
        total: items.length,
        counts: state?.counts ?? {},
        items: structuredClone(items.slice(offset, offset + limit)),
        next_offset: items.length > offset + limit ? offset + limit : null,
      });
    },
    "task.continue": ({ task_id }, { answer, refuse }) => {
      const task = this.tasks.get(task_id);
      if (task?.wait_reason === "routine-pause")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Resume the routine first.",
        });
      if (task) task.status = "ready";
      answer({ accepted: !!task });
    },
    "task.go_on_at_reset": ({ task_id }, { answer }) => {
      const limit = this.tasks.get(task_id)?.plan_limit;
      if (limit) limit.goes_on_at = limit.resets_at;
      answer({ accepted: !!limit });
    },
    "task.stop": ({ task_id }, { answer }) => {
      const task = this.tasks.get(task_id);
      if (task) {
        task.status = "stopped";
        task.stop_requested = true;
      }
      answer({ accepted: !!task });
    },
  };

  private asListed(card: ExecutionCard): ExecutionCard {
    const reviews = card.reviews?.map((review) => this.approvals.get(review.id) ?? review);
    const waiting = reviews?.some((review) => review.status === "pending");
    const needs_you = waiting ? true : card.needs_you;
    return {
      ...card,
      ...(reviews !== undefined ? { reviews } : {}),
      ...(needs_you !== undefined ? { needs_you } : {}),
    };
  }
}
