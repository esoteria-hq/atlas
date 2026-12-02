// What the fake engine's two heaviest first reads leave out when the desktop asks, as the engine
// does: `execution.list` with `discussion: "newest"` lists each card's newest exchange (the user's
// last message and what came after it) and how many earlier messages it left out, and with
// `followups: "live"` each follow-up still going and the newest (atlas/api/executions.py
// `_listed`); `routine.list` with `run_results: false` empties each run's result, its words in
// `run_words`, and with `run_words: "start"` only the start of a finished run's
// (atlas/api/routines.py `shown`), the rest in `routine.run_words`.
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

/** Where the discussion's newest exchange starts: the user's last message, else its last. */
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

/** How much of a finished run's words a list asked for their start carries, as the engine's. */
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

/** The routine as routine.list carries it for `run_results` and `run_words`. */
export function listedRuns(
  routine: RoutineView,
  { run_results = true, run_words = "whole" }: RoutineListParams = {},
): RoutineView {
  const runs = routine.runs ?? [];
  const words = Object.entries(wholeWords(routine)).map(([id, said]) => [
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
    "run_results" in params ? exchange.refuse(refused) : routines(params, exchange);
}
