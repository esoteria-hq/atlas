// A chat under way: a chat of this area, shown at once while Atlas works on it. On an area page
// it is a card with title, connector chain, live step, semantic progress bar, and footer orb. On
// Work overview it stays a compact inset row. It opens its chat and disappears when work ends.
import { useQueries } from "@tanstack/react-query";
import type {
  TaskListResult,
  TaskProgressTone,
  TaskProgressView,
  TaskView,
} from "../../../../contract/generated";
import { useSessionMarks } from "../../../api/chat-extras";
import { useEngine } from "../../../api/engine-context";
import { Orb } from "../../../components/orb/Orb";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { jobWorks } from "../../session";
import { cn } from "../../../lib/utils";
import type { AreaChat, RunProgress } from "./board-data";
import { WORK } from "../work-words";
import { doneOf } from "./board-words";

/** The newest chats asked whether they still work: a shelf shows one row. */
export const MOST_WATCHED = 12;
const LIVE_EVERY_MS = 1_000;
const QUIET_EVERY_MS = 15_000;

const BAR_TONE: Readonly<Record<TaskProgressTone, { track: string; fill: string }>> = {
  grow: { track: "bg-grow-soft", fill: "bg-grow" },
  save: { track: "bg-save-soft", fill: "bg-save" },
  neutral: { track: "bg-work-soft", fill: "bg-work" },
};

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

const textOf = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value.trim() : null;

const toneOf = (value: unknown): TaskProgressTone | undefined =>
  value === "grow" || value === "save" || value === "neutral" ? value : undefined;

const connectorsOf = (value: unknown): string[] | undefined => {
  if (!Array.isArray(value)) return undefined;
  const items = value.map(textOf).filter((item): item is string => item !== null);
  return items.length > 0 ? items : undefined;
};

/** Structured task progress (`TaskProgressView`), with defensive fallback for older untyped tasks
 * used in tests. Returns null when nothing concrete is present. */
export function progressOf(task: TaskView | object): RunProgress | null {
  const shape: unknown = Reflect.get(task, "progress");
  const said: Partial<TaskProgressView> | Record<string, unknown> =
    typeof shape === "object" && shape !== null ? shape : {};
  const done = count(Reflect.get(said, "done"));
  const total = count(Reflect.get(said, "total"));
  const step = textOf(Reflect.get(said, "step")) ?? textOf(Reflect.get(task, "step"));
  const connectors = connectorsOf(Reflect.get(said, "connectors"));
  const tone = toneOf(Reflect.get(said, "tone"));
  const metricLabel = textOf(Reflect.get(said, "metric_label"));
  const pair = done !== null && total !== null && total > 0 && done <= total;
  if (!pair && !step && !connectors && !metricLabel && (!tone || tone === "neutral")) return null;
  return {
    done: pair ? done : null,
    total: pair ? total : null,
    step,
    ...(connectors ? { connectors } : {}),
    ...(tone ? { tone } : {}),
    ...(metricLabel ? { metricLabel } : {}),
  };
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
  /** Inside a card (the Work page's), on chalk; else a card of its own. */
  inset?: boolean;
  onOpen: () => void;
}) {
  const counted =
    progress && progress.done !== null && progress.total !== null
      ? { done: progress.done, total: progress.total }
      : null;
  const said = counted ? doneOf(counted.done, counted.total) : null;
  const metric = progress?.metricLabel || said;
  const barTone = BAR_TONE[progress?.tone ?? "neutral"];
  const connectors = progress?.connectors ?? [];
  const bar = (
    <span
      role="progressbar"
      aria-label={WORK.onIt}
      aria-valuemin={counted ? 0 : undefined}
      aria-valuemax={counted?.total}
      aria-valuenow={counted?.done}
      data-run-bar=""
      className={cn("block h-1 w-full overflow-hidden rounded-full", barTone.track)}
    >
      <span
        className={cn(
          "block h-full origin-left rounded-full",
          barTone.fill,
          !counted && "animate-skeleton motion-reduce:animate-none",
        )}
        style={counted ? { transform: `scaleX(${counted.done / counted.total})` } : undefined}
      />
    </span>
  );

  if (inset) {
    return (
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-work-running=""
        data-working=""
        aria-label={title}
        aria-description={[WORK.onIt, progress?.step, metric].filter(Boolean).join(", ")}
        onClick={onOpen}
        className="flex w-full min-w-0 flex-col gap-2.5 rounded-inset bg-paper px-4 py-3.5 text-left hover:bg-paper-3"
      >
        <span className="flex min-w-0 items-center gap-2.5">
          <span className="flex-none rounded-md bg-work-soft px-2 py-0.5 text-faint font-medium text-work">
            {WORK.onIt}
          </span>
          <span className="min-w-0 truncate text-meta font-medium text-ink">{title}</span>
          {metric && (
            <span
              data-run-count=""
              className="ml-auto flex-none text-faint text-ink-3 tabular-nums"
            >
              {metric}
            </span>
          )}
        </span>
        {bar}
        {progress?.step && (
          <span data-run-step="" className="truncate text-faint text-ink-3">
            {progress.step}
          </span>
        )}
      </button>
    );
  }

  return (
    <button
      type="button"
      data-raw="tile"
      {...ROVING_ROW}
      data-work-running=""
      data-working=""
      aria-label={title}
      aria-description={[WORK.onIt, progress?.step, metric].filter(Boolean).join(", ")}
      onClick={onOpen}
      className="flex h-full w-full min-w-0 flex-col gap-2.5 rounded-sheet bg-paper-2 px-4 py-3.5 text-left shadow-(--shadow-card) hover:bg-paper"
    >
      <span className="min-w-0 truncate text-meta font-medium text-ink">{title}</span>
      {connectors.length > 0 && (
        <span
          data-run-connectors=""
          className="flex min-w-0 flex-wrap items-center gap-1 text-faint text-ink-3"
        >
          {connectors.map((name, i) => (
            <span key={`${name}-${i}`} className="inline-flex min-w-0 items-center gap-1">
              {i > 0 && (
                <span aria-hidden="true" className="text-ink-3">
                  →
                </span>
              )}
              <span className="max-w-full truncate rounded-md bg-paper px-1.5 py-0.5 text-faint font-medium text-ink-2 shadow-(--shadow-line)">
                {name}
              </span>
            </span>
          ))}
        </span>
      )}
      {progress?.step && (
        <span data-run-step="" className="min-w-0 truncate text-faint text-ink-3">
          {progress.step}
        </span>
      )}
      {bar}
      <span className="mt-auto flex min-w-0 items-center justify-between gap-2 pt-0.5">
        <span className="flex min-w-0 items-center gap-1.5 text-faint font-medium text-ink-3">
          <Orb size={14} state="working" />
          <span className="truncate">{WORK.onIt}</span>
        </span>
        {metric && (
          <span data-run-count="" className="flex-none text-faint text-ink-3 tabular-nums">
            {metric}
          </span>
        )}
      </span>
    </button>
  );
}
