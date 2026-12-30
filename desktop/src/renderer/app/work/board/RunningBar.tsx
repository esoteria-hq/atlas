// A chat under way: a chat of this area, in its place at once while Atlas works on it, with no
// light. `Atlas is on it`, the chat's name (or its first message as the chat list shortens it) and
// the step the engine names. A thin plum bar fills by the done-of-total when the engine sends one;
// else the working dots move beside the name, since how far it has got isn't known. It opens its
// chat. A chat is drawn only while its work goes on (`jobWorks`); when the work ends it is gone.
import { useQueries } from "@tanstack/react-query";
import type { TaskListResult } from "../../../../contract/generated";
import { useSessionMarks } from "../../../api/chat-extras";
import { useEngine } from "../../../api/engine-context";
import { WorkingDots } from "../../../components/working-dots";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { jobWorks } from "../../session";
import { cn } from "../../../lib/utils";
import type { AreaChat, RunProgress } from "./board-data";
import { WORK } from "../work-words";
import { doneOf } from "./board-words";
import { Progress } from "../../../components/progress";

/** The newest chats asked whether they still work: a shelf shows one row. */
export const MOST_WATCHED = 12;
const LIVE_EVERY_MS = 1_000;
const QUIET_EVERY_MS = 15_000;

/** The chats among `chats` (newest first) whose work goes on now, read as the chat's own task panel
 * reads them (the same query, so a chat open elsewhere shares it). */
export function useWorking(chats: readonly string[]): {
  working: ReadonlySet<string>;
  progress: ReadonlyMap<string, RunProgress>;
} {
  const engine = useEngine();
  const { marks, pending } = useSessionMarks();
  const candidates = pending
    ? []
    : marks !== null
      ? chats.filter((session) => marks[session] === "working")
      : chats;
  const watched = candidates.slice(0, MOST_WATCHED);
  const reads = useQueries({
    queries: watched.map((session) => ({
      queryKey: ["durable-tasks", session, null] as const,
      queryFn: () => engine.request("task.list", { session_id: session, latest: true }),
      refetchInterval: (query: { state: { data?: TaskListResult | undefined } }) =>
        jobWorks(query.state.data?.tasks ?? []) ? LIVE_EVERY_MS : QUIET_EVERY_MS,
    })),
  });
  const working = new Set<string>();
  const progress = new Map<string, RunProgress>();
  watched.forEach((session, i) => {
    const tasks = reads[i]?.data?.tasks ?? [];
    if (tasks.length === 0 || !jobWorks(tasks)) return;
    working.add(session);
    const lead = tasks.find((task) => !task.parent_id);
    const said = lead ? progressOf(lead) : null;
    if (said) progress.set(session, said);
  });
  return { working, progress };
}

const count = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.floor(value) : null;

/** A task's done-of-total and current step, read defensively: the task contract carries no
 * `progress`, and a field sent with another shape is left out. Null when it says nothing. */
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

/** What a running tile is called: its chat's name, else its first message. */
export const runningTitle = (chat: AreaChat): string => chat.title || chat.preview;

export function RunningBar({
  title,
  progress = null,
  inset = false,
  onOpen,
}: {
  title: string;
  /** How far it has got, when the engine says. */
  progress?: RunProgress | null;
  /** Inside a card (the Work page's), its name and how far alone; else a card of its own. */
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
      title={inset ? [WORK.onIt, progress?.step].filter(Boolean).join(". ") : undefined}
      aria-description={[WORK.onIt, progress?.step, said].filter(Boolean).join(", ")}
      onClick={onOpen}
      className={cn(
        "flex w-full min-w-0 flex-col text-left",
        inset
          ? "gap-2 rounded-inset bg-paper px-3 py-2.5 hover:bg-paper-3"
          : "gap-2.5 rounded-paper-2 bg-paper-2 px-4 py-3.5 shadow-(--shadow-card) hover:bg-paper",
      )}
    >
      <span className="flex min-w-0 items-center gap-2.5">
        {!inset && (
          <span className="flex-none rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
            {WORK.onIt}
          </span>
        )}
        <span className="min-w-0 truncate text-meta font-medium text-ink">{title}</span>
        {!counted && (
          <span className="ml-auto flex flex-none">
            <WorkingDots />
          </span>
        )}
        {said && (
          <span data-run-count="" className="ml-auto flex-none text-faint text-ink-3 tabular-nums">
            {said}
          </span>
        )}
      </span>
      {counted && (
        <span
          role="progressbar"
          aria-label={WORK.onIt}
          aria-valuemin={0}
          aria-valuemax={counted.total}
          aria-valuenow={counted.done}
          data-run-bar=""
          className="block"
        >
          <Progress share={counted.done / counted.total} />
        </span>
      )}
      {!inset && progress?.step && (
        <span data-run-step="" className="truncate text-faint text-ink-3">
          {progress.step}
        </span>
      )}
    </button>
  );
}
