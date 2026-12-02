// The running tile (FIX-SPEC-AREAS 4.2, A-R17 as amended at the early look): a start made from this
// page, in its place at once while Atlas works on it. The starter's title, or the first 60
// characters said; the working orb and `Atlas is on it.`, which is the sign, with no light. It opens
// its chat. A record is drawn only while its chat's work goes on (`jobWorks`); when the work ends the
// tile is gone. With areas ask 1 (V29) work not started from the page runs here too.
import { useQueries } from "@tanstack/react-query";
import type { TaskListResult } from "../../../../contract/generated";
import { useEngine } from "../../../api/engine-context";
import { Orb } from "../../../components/orb/Orb";
import { jobWorks } from "../../session";
import type { Area } from "../areas";
import type { StartedHere } from "../started-here";
import { cn } from "../../../lib/utils";
import type { RunProgress } from "./board-data";
import { doneOf, RUNNING, SAID_MOST } from "./board-words";
import { BoardTile } from "./Tile";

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
 * them yet (V66, V29); a field it sends with another shape is left out. Null when it says nothing. */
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

export function RunningTile({
  title,
  record,
  progress = null,
  onOpen,
}: {
  title: string;
  record: StartedHere;
  /** How far it has got, when the engine says (A-R34); nothing is drawn for it otherwise. */
  progress?: RunProgress | null;
  onOpen: () => void;
}) {
  const counted =
    progress && progress.done !== null && progress.total !== null
      ? doneOf(progress.done, progress.total)
      : null;
  return (
    <BoardTile
      tile="running"
      id={record.id}
      label={title}
      description={[RUNNING, progress?.step, counted].filter(Boolean).join(", ")}
      onOpen={onOpen}
      face
    >
      <span className="flex size-full flex-col justify-between p-4" role="status">
        <span className="flex min-w-0 flex-col gap-0.5">
          <span
            className={cn(
              "text-title font-medium text-ink [overflow-wrap:anywhere]",
              progress?.step ? "line-clamp-1" : "line-clamp-2",
            )}
          >
            {title}
          </span>
          {progress?.step && (
            <span data-run-step="" className="truncate text-meta text-ink-3">
              {progress.step}
            </span>
          )}
        </span>
        <span className="flex items-center gap-2 text-faint text-ink-3">
          <span data-tile-visual="" className="inline-flex">
            <Orb size={24} state="working" />
          </span>
          <span>{RUNNING}</span>
          {counted && (
            <span data-run-count="" className="ml-auto text-ink tabular-nums">
              {counted}
            </span>
          )}
        </span>
      </span>
    </BoardTile>
  );
}
