// What the fake engine's two heaviest first reads leave out when the desktop asks, as the engine
// does.
import {
  RPC_ERROR_CODES,
  type ExecutionCard,
  type ExecutionListParams,
  type HistoryMessage,
  type RoutineListParams,
  type RoutineRunWords,
  type RoutineView,
  type TaskView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

function newestExchange(discussion: readonly HistoryMessage[]): number {
  const asked = discussion.flatMap((message, at) => (message.role === "rep" ? [at] : []));
  return asked.at(-1) ?? Math.max(discussion.length - 1, 0);
}

const FINISHED = new Set(["completed", "failed", "stopped"]);

/** The card as execution.list carries it for `discussion` and `followups`. */
export function listedDiscussion(
  card: ExecutionCard,
  { discussion = "all", followups = "all" }: ExecutionListParams = {},
): ExecutionCard {
  const whole = card.discussion ?? [];
  const kept = discussion === "newest" ? whole.slice(newestExchange(whole)) : whole;
  const asked = card.followups ?? [];
  const live = asked.filter((task, at) => at === asked.length - 1 || !FINISHED.has(task.status));
  const listed = followups === "live" ? live : asked;
  return {
    ...card,
    discussion: kept,
    discussion_left_out: whole.length - kept.length,
    followups: listed,
    followups_left_out: asked.length - listed.length,
  };
}

const START = 280;

/** Every run's words whole: the ones a test gave, else its result, as the engine words a run with
 * no card words. */
export function wholeWords(routine: RoutineView): Record<string, RoutineRunWords> {
  const runs = routine.runs ?? [];
  const words = Object.fromEntries(runs.map((run) => [run.id, { text: run.result.trim() }]));
  return { ...words, ...routine.run_words };
}

const startOf = (run: TaskView | undefined, words: RoutineRunWords): RoutineRunWords => {
  const text = words.text ?? "";
  return run && FINISHED.has(run.status) && text.length > START
    ? { ...words, text: text.slice(0, START), cut: true }
    : words;
};

/** The routine as routine.list carries it for `run_results`, `run_words` and `runs`. */
export function listedRuns(
  routine: RoutineView,
  { run_results = true, run_words = "whole", runs: which = "all" }: RoutineListParams = {},
): RoutineView {
  const all = routine.runs ?? [];
  const newest = Math.max(...all.map((run) => run.created_at));
  const runs =
    which === "newest"
      ? all.filter((run) => run.created_at === newest || !FINISHED.has(run.status))
      : all;
  const listed = new Set(runs.map((run) => run.id));
  const words = Object.entries(wholeWords(routine))
    .filter(([id]) => which === "all" || listed.has(id))
    .map(([id, said]) => [
      id,
      run_words === "start"
        ? startOf(
            runs.find((run) => run.id === id),
            said,
          )
        : said,
    ]);
  return {
    ...routine,
    run_words: Object.fromEntries(words),
    runs: run_results ? runs : runs.map((run) => ({ ...run, result: "" })),
    runs_left_out: runs.length < all.length,
  };
}

/** The engine as it was before these params (a rollback, a desktop released first): its strict
 * check refuses a field it doesn't know, as atlas/api/rpc_errors.py words it. */
export function olderEngine(engine: FakeEngine): void {
  const refused = { code: RPC_ERROR_CODES.INVALID_PARAMS, message: "Remove unsupported fields." };
  const list = engine.handlers["execution.list"];
  engine.handlers["execution.list"] = (params, exchange) =>
    "discussion" in params ? exchange.refuse(refused) : list(params, exchange);
  const routines = engine.handlers["routine.list"];
  engine.handlers["routine.list"] = (params, exchange) =>
    "runs" in params || "routine_id" in params
      ? exchange.refuse(refused)
      : routines(params, exchange);
}
