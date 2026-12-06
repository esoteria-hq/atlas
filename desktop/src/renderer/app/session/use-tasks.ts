// The engine's tasks behind a session's panel and its questions: the session's latest task with its
// subagents (or one task's, `taskId`), read every second while one is live or the session's run
// goes, else every 15 seconds, and once more when the run ends; the chat's hand-overs across
// every turn (`useHandOvers`); and which of some sessions wait on the user, from those same reads
// (`useSessionsWaitingOnUser`).
import {
  matchQuery,
  type Query,
  type QueryClient,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";
import type { TaskListResult, TaskView } from "../../../contract/generated";
import { MARKS_KEY, type SessionMark } from "../../api/chat-extras";
import { useEngine } from "../../api/engine-context";
import { keepNow, kept } from "../../api/page-copy";
import { useOutOfDate } from "../../components/out-of-date";
import { isRecord } from "../../../shared/narrow";
import { useEachEnding } from "../../store/screen";
import { needsTheRep, WORKING_WAITS } from "../../lib/wait-words";

/** Statuses that change on their own soon. */
const LIVE = new Set(["ready", "running"]);
const LIVE_EVERY_MS = 1_000;
const QUIET_EVERY_MS = 15_000;

const isLive = (task: TaskView) =>
  LIVE.has(task.status) || (task.status === "waiting" && task.wait_reason === "children");

/** The read `useTasks` makes: the session's latest task with its subagents, or one task's. Kept
 * (ESO-484): a chat waiting on the user's answer opens with its question, and the rail says it
 * waits, before Atlas lists its tasks. */
const tasksQuery = (
  engine: ReturnType<typeof useEngine>,
  sessionId: string | null,
  taskId: string | null = null,
) => ({
  queryKey: ["durable-tasks", sessionId, taskId],
  queryFn: () =>
    engine.request(
      "task.list",
      taskId ? { task_id: taskId } : { session_id: sessionId, latest: true },
    ),
  ...kept,
});

export function useTasks({
  sessionId,
  taskId,
  running = false,
}: {
  sessionId: string | null;
  taskId?: string;
  /** The session's run is going in this window: a new task may start at any moment. Given as a
   * test of the tasks last read, it is read every second only while that holds. */
  running?: boolean | ((tasks: TaskView[]) => boolean);
}) {
  const engine = useEngine();
  const reads = !!sessionId || !!taskId;
  const read = useQuery({
    ...tasksQuery(engine, sessionId, taskId),
    enabled: reads,
    refetchInterval: (query) => {
      const tasks = query.state.data?.tasks ?? [];
      const goes = typeof running === "function" ? running(tasks) : running;
      return goes || tasks.some(isLive) ? LIVE_EVERY_MS : QUIET_EVERY_MS;
    },
  });
  const { refetch } = read;
  const stopped = running === false;
  useEffect(() => {
    if (reads && stopped) void refetch();
  }, [reads, stopped, refetch]);
  return read;
}

/** Whether a durable-tasks query's list holds `task`. */
function listsTask(listed: unknown, task: string): boolean {
  return (
    isRecord(listed) &&
    Array.isArray(listed.tasks) &&
    listed.tasks.some((item) => isRecord(item) && item.id === task)
  );
}

/** `task` as it stands once the user's answer went: its wait on them over, Atlas taking it up. */
const answeredTask = (task: TaskView): TaskView =>
  task.status === "waiting" && task.wait_reason === "answer"
    ? { ...task, status: "ready", wait_reason: null, optional_question_id: null }
    : { ...task, optional_question_id: null };

/** The user's answer to `task`'s question in `session` went. The chat's tasks and the rail's marks
 * stop waiting on them at once, in the window and in its page copy, and are read again, with the
 * task's questions and the chat's answered ones; what comes back is in the copy at once too.
 * Live 2026-11-26 (run 2026-11-26-06-52-09-35): a question answered within a second of a relaunch
 * came back for a third of a second, written to the copy a second after its read, and the rail
 * said "waits on you" for as long as its 3 s marks timer. */
export async function answeredNow(queries: QueryClient, session: string, task: string) {
  const tasksOf = (query: Query) => {
    const [kind, owner, root] = query.queryKey;
    return (
      kind === "durable-tasks" &&
      (owner === session || root === task || listsTask(query.state.data, task))
    );
  };
  const marks = (query: Query) => matchQuery({ queryKey: MARKS_KEY, exact: true }, query);
  for (const query of queries.getQueryCache().findAll({ predicate: tasksOf })) {
    queries.setQueryData<TaskListResult>(query.queryKey, (listed) =>
      listed && listsTask(listed, task)
        ? { ...listed, tasks: listed.tasks.map((t) => (t.id === task ? answeredTask(t) : t)) }
        : listed,
    );
    keepNow(query.queryKey);
  }
  queries.setQueryData<Record<string, SessionMark>>(MARKS_KEY, (now) => {
    if (now?.[session] !== "needsYou") return now;
    const { [session]: _answered, ...rest } = now;
    return rest;
  });
  keepNow(MARKS_KEY);
  const reread = (query: Query) => {
    const [kind, owner] = query.queryKey;
    if (kind === "task-questions") return owner === task;
    if (kind === "answered-questions") return owner === session;
    return tasksOf(query) || marks(query);
  };
  await queries.invalidateQueries({ predicate: reread });
  for (const query of queries.getQueryCache().findAll({ predicate: reread }))
    keepNow(query.queryKey);
}

/** A helper waiting for the user to hand back the cloud computer it asked them to take over. */
export const waitsOnHandOver = (task: TaskView) =>
  task.status === "waiting" && task.wait_reason === "sign-in";

/** The chat's hand-overs: every helper of any of its turns that asked the user to Take over,
 * oldest first, each with the call that started it (`started_by`), whatever its status. Read every
 * second while the chat works or one of them is live, else every 15 seconds, as the job is. */
export function useHandOvers({
  sessionId,
  working,
}: {
  sessionId: string | null;
  working: boolean;
}): TaskView[] {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["durable-tasks", sessionId, "hand-overs"],
    enabled: !!sessionId,
    queryFn: () => engine.request("task.list", { session_id: sessionId, hand_overs: true }),
    refetchInterval: (query) =>
      working || (query.state.data?.tasks ?? []).some(isLive) ? LIVE_EVERY_MS : QUIET_EVERY_MS,
  });
  // A Hand back keeps its ending and carries its helper on: read again at once, so the card
  // settles with the ending instead of showing Take over until the next read.
  const queries = useQueryClient();
  useEachEnding(
    () => void queries.invalidateQueries({ queryKey: ["durable-tasks", sessionId, "hand-overs"] }),
  );
  return (read.data?.tasks ?? []).filter((task) => !task.superseded);
}

/** A task waiting on the rep's answer to Atlas's questions. */
export const waitsOnAnswer = (task: TaskView) =>
  task.status === "waiting" && task.wait_reason === "answer" && !task.superseded;

/** The wait of a job whose run ended while a coding job it launched still works: the coding job's
 * card says how it stands. */
const CODING_JOB_WAIT = "coding-job";

/** The session's job is still Atlas at work: running, queued for its next run, or waiting on its
 * own helpers or a busy provider. Not while it waits on the user, while Forget everything holds it
 * back (it says so instead: `held_line`), while only its coding jobs work (their cards say so), or
 * once it ended. */
export function jobWorks(tasks: TaskView[]): boolean {
  const job = tasks.find((task) => !task.parent_id);
  if (!job || job.held_line) return false;
  if (job.status === "ready" || job.status === "running") return true;
  const wait = job.wait_reason ?? "";
  return job.status === "waiting" && wait !== CODING_JOB_WAIT && WORKING_WAITS.has(wait);
}

/** The session's job waiting on the user (an answer to Atlas's question, a card's yes, a fix),
 * not held back by Forget everything. */
export function jobWaitsOnUser(tasks: TaskView[]): TaskView | null {
  const job = tasks.find((task) => !task.parent_id);
  if (!job || job.status !== "waiting" || job.superseded || job.held_line) return null;
  return needsTheRep(job.wait_reason) ? job : null;
}

/** Of `sessionIds`, those whose job waits on the user, read from the lists `useTasks` keeps for
 * each, without polling them again. */
export function useSessionsWaitingOnUser(sessionIds: readonly string[]): ReadonlySet<string> {
  const engine = useEngine();
  const reads = useQueries({
    queries: sessionIds.map((sessionId) => tasksQuery(engine, sessionId)),
  });
  return new Set(sessionIds.filter((_, i) => jobWaitsOnUser(reads[i]?.data?.tasks ?? [])));
}

/** The Status line while a turn has ended on its helpers and they still work: the orb and dots
 * alone left the user asking "what's happening?" (live 2026-11-09). */
const HELPERS_LINE = "is running background tasks";

/** What the Status line says while no run goes: `HELPERS_LINE` while the job waits on its
 * helpers, else nothing (the orb and dots alone). */
function lineBetweenRuns(job: TaskView | null): string | null {
  return job?.status === "waiting" && job.wait_reason === "children" ? HELPERS_LINE : null;
}

/** A chat's job as its last reply shows it, read once for the reply's keys, plan and cards. */
export interface ChatJob {
  /** The session's latest top-level task; null before it has one. */
  task: TaskView | null;
  /** Its helper jobs still current. */
  helpers: TaskView[];
  /** Atlas is still at work on it: a run going in this window, or the job working as last read.
   * A read that failed counts as not working, so nothing waits on it forever. */
  working: boolean;
  /** The Status line while the job works between runs (`lineBetweenRuns`). */
  line: string | null;
  /** What the chat is told while Forget everything holds the job back; null when nothing does. */
  held: string | null;
  /** Work can still be stopped while it is held back, or while a cloud effect waits for
   * reconciliation. */
  canStop: boolean;
  /** The last read of it failed. */
  unreadable: boolean;
  /** Its reads have kept failing, so what the chat shows of it may be out of date. */
  outOfDate: boolean;
  refresh: () => void;
}

export function useChatJob({
  sessionId,
  running,
}: {
  sessionId: string | null;
  running: boolean;
}): ChatJob {
  const read = useTasks({ sessionId, running });
  const outOfDate = useOutOfDate([read]);
  const { refetch } = read;
  const refresh = () => void refetch();
  const tasks = read.data?.tasks ?? [];
  const task = tasks.find((t) => !t.parent_id) ?? null;
  const working = running || (!read.isError && jobWorks(tasks));
  const held = (!read.isError && task?.held_line) || null;
  return {
    task,
    helpers: task ? tasks.filter((t) => t.parent_id === task.id && !t.superseded) : [],
    working,
    line: read.isError ? null : lineBetweenRuns(task),
    held,
    canStop:
      working ||
      !!held ||
      (!read.isError &&
        task?.status === "waiting" &&
        task.wait_reason === "reconciliation" &&
        !task.superseded),
    unreadable: read.isError,
    outOfDate,
    refresh,
  };
}
