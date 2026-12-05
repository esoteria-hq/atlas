// A start under way (FIX-SPEC-AREAS 4.2, A-R17 as amended; the Work redesign): a start made from an
// area, in its place at once while Atlas works on it, with no light. `Atlas is on it`, the
// starter's title (or the first 60 characters said), a thin plum bar and the step the engine names.
// The bar fills by the done-of-total when the engine sends one; else it breathes, its length
// unknown. It opens its chat. A record is drawn only while its chat's work goes on (`jobWorks`);
// when the work ends it is gone.
import { useQueries } from "@tanstack/react-query";
import type { TaskListResult } from "../../../../contract/generated";
import { useEngine } from "../../../api/engine-context";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { jobWorks } from "../../session";
import type { Area } from "../areas";
import type { StartedHere } from "../started-here";
import { cn } from "../../../lib/utils";
import type { RunProgress } from "./board-data";
import { WORK } from "../work-words";
import { doneOf, SAID_MOST } from "./board-words";

/** The newest records whose chats are asked whether they still work: a shelf shows one row. */
export const MOST_WATCHED = 12;
const LIVE_EVERY_MS = 1_000;
const QUIET_EVERY_MS = 15_000;

/** The records worth asking about: the newest with a chat. */
export const watchedOf = (records: readonly StartedHere[]) =>
  records.filter((one) => one.session).slice(0, MOST_WATCHED);

/** The chats among `records` whose work goes on now, read as the chat's own task panel reads them
 * (the same query, so a chat open elsewhere shares it). */
export function useWorking(records: readonly StartedHere[]): {
  working: ReadonlySet<string>;
  progress: ReadonlyMap<string, RunProgress>;
} {
  const engine = useEngine();
  const watched = watchedOf(records);
  const reads = useQueries({
    queries: watched.map((one) => ({
      queryKey: ["durable-tasks", one.session, null] as const,
      queryFn: () => engine.request("task.list", { session_id: one.session, latest: true }),
      refetchInterval: (query: { state: { data?: TaskListResult } }) =>
        jobWorks(query.state.data?.tasks ?? []) ? LIVE_EVERY_MS : QUIET_EVERY_MS,
    })),
  });
  const working = new Set<string>();
  const progress = new Map<string, RunProgress>();
  watched.forEach((one, i) => {
    const tasks = reads[i]?.data?.tasks ?? [];
    if (!one.session || tasks.length === 0 || !jobWorks(tasks)) return;
    working.add(one.session);
    const lead = tasks.find((task) => !task.parent_id);
    const said = lead ? progressOf(lead) : null;
    if (said) progress.set(one.session, said);
  });
  return { working, progress };
}

const count = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : null;

/** A task's done-of-total and current step, read defensively (A-R34): the engine does not send
 * them yet (V66, V29); a field it sends with another shape is left out. Null when it says
 * nothing. */
export function progressOf(task: object): RunProgress | null {
  const shape: unknown = Reflect.get(task, "progress");
  const said = typeof shape === "object" && shape !== null ? shape : {};
  const done = count(Reflect.get(said, "done"));
  const total = count(Reflect.get(said, "total"));
  const stepWords: unknown = Reflect.get(task, "step") ?? Reflect.get(said, "step");
  const step = typeof stepWords === "string" && stepWords.trim() ? stepWords.trim() : null;
  const pair = done !== null && total !== null && total > 0 && done <= total;
  if (!pair && !step) return null;
  return { done: pair ? done : null, total: pair ? total : null, step };
}

/** What a running tile is called: its starter's title, else the start of what was said. */
export function runningTitle(area: Pick<Area, "starters">, record: StartedHere): string {
  const starter = record.starterId
    ? area.starters.find((one) => one.id === record.starterId)
    : undefined;
  if (starter) return starter.title;
  const words = record.words.trim();
  return words.length > SAID_MOST ? `${words.slice(0, SAID_MOST).trimEnd()}…` : words;
}

export function RunningBar({
  title,
  progress = null,
  inset = false,
  onOpen,
}: {
  title: string;
  /** How far it has got, when the engine says (A-R34). */
  progress?: RunProgress | null;
  /** Inside a card (the Work page's), on chalk; else a card of its own. */
  inset?: boolean;
  onOpen: () => void;
}) {
  const counted =
    progress && progress.done !== null && progress.total !== null
      ? { done: progress.done, total: progress.total }
      : null;
  const said = counted ? doneOf(counted.done, counted.total) : null;
  return (
    <button
      type="button"
      data-raw="tile"
      {...ROVING_ROW}
      data-work-running=""
      data-working=""
      aria-label={title}
      aria-description={[WORK.onIt, progress?.step, said].filter(Boolean).join(", ")}
      onClick={onOpen}
      className={cn(
        "flex w-full min-w-0 flex-col gap-2.5 px-4 py-3.5 text-left",
        inset
          ? "rounded-inset bg-paper hover:bg-paper-3"
          : "rounded-sheet bg-paper-2 shadow-(--shadow-card) hover:bg-paper",
      )}
    >
      <span className="flex min-w-0 items-center gap-2.5">
        <span className="flex-none rounded-md bg-work-soft px-2 py-0.5 text-faint font-medium text-work">
          {WORK.onIt}
        </span>
        <span className="min-w-0 truncate text-meta font-medium text-ink">{title}</span>
        {said && (
          <span data-run-count="" className="ml-auto flex-none text-faint text-ink-3 tabular-nums">
            {said}
          </span>
        )}
      </span>
      <span
        role="progressbar"
        aria-label={WORK.onIt}
        aria-valuemin={counted ? 0 : undefined}
        aria-valuemax={counted?.total}
        aria-valuenow={counted?.done}
        data-run-bar=""
        className="block h-1 overflow-hidden rounded-full bg-work-soft"
      >
        <span
          className={cn(
            "block h-full origin-left rounded-full bg-work",
            !counted && "animate-skeleton motion-reduce:animate-none",
          )}
          style={counted ? { transform: `scaleX(${counted.done / counted.total})` } : undefined}
        />
      </span>
      {progress?.step && (
        <span data-run-step="" className="truncate text-faint text-ink-3">
          {progress.step}
        </span>
      )}
    </button>
  );
}
