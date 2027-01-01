// The engine's tasks behind a session's panel, its questions and hand-overs, polled while live.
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
import { MARKS_KEY, type ChatSessionMark } from "../../api/chat-extras";
import { ANSWERED_QUESTIONS } from "../../api/chat-pages";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS } from "../../api/executions";
import { keepNow, kept } from "../../api/page-copy";
import { useOutOfDate } from "../../components/out-of-date";
import { isRecord } from "../../../shared/narrow";
import { useEachEnding } from "../../store/screen";
import { useReachNow } from "../../store/reach";
import { needsTheRep, WORKING_WAITS } from "../../lib/wait-words";

const LIVE = new Set(["ready", "running"]);
/** How often a chat reads its tasks again while one is live. */
export const LIVE_EVERY_MS = 1_000;
const QUIET_EVERY_MS = 15_000;

const isLive = (task: TaskView) =>
  LIVE.has(task.status) || (task.status === "waiting" && task.wait_reason === "children");

const isWaiting = (task: TaskView) => task.status === "waiting";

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
  taskId?: string | undefined;
  running?: boolean | ((tasks: TaskView[]) => boolean);
}) {
  const engine = useEngine();
  const open = useReachNow() === "open";
  const reads = !!sessionId || !!taskId;
  const read = useQuery({
    ...tasksQuery(engine, sessionId, taskId),
    enabled: reads && open,
    refetchInterval: (query) => {
      const tasks = query.state.data?.tasks ?? [];
      const goes = typeof running === "function" ? running(tasks) : running;
      if (goes || tasks.some(isLive)) return LIVE_EVERY_MS;
      return tasks.some(isWaiting) ? QUIET_EVERY_MS : false;
    },
  });
  const { refetch } = read;
  const stopped = running === false;
  useEffect(() => {
    if (reads && open && stopped) void refetch();
  }, [reads, open, stopped, refetch]);
  return read;
}

function listsTask(listed: unknown, task: string): boolean {
  return (
    isRecord(listed) &&
    Array.isArray(listed.tasks) &&
    listed.tasks.some((item) => isRecord(item) && item.id === task)
  );
}

const settledTask = (task: TaskView, status: "ready" | "completed"): TaskView =>
  task.status === "waiting" && task.wait_reason === "answer"
    ? { ...task, status, wait_reason: null, optional_question_id: null }
    : { ...task, optional_question_id: null };

async function settleTaskNow(
  queries: QueryClient,
  session: string,
  task: string,
  status: "ready" | "completed",
) {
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
        ? {
            ...listed,
            tasks: listed.tasks.map((t) => (t.id === task ? settledTask(t, status) : t)),
          }
        : listed,
    );
    keepNow(query.queryKey);
  }
  queries.setQueryData<Record<string, ChatSessionMark>>(MARKS_KEY, (now) => {
    if (now?.[session] !== "needsYou") return now;
    const { [session]: _answered, ...rest } = now;
    return rest;
  });
  keepNow(MARKS_KEY);
  const reread = (query: Query) => {
    const [kind, owner] = query.queryKey;
    if (kind === "task-questions") return owner === task;
    if (kind === ANSWERED_QUESTIONS) return owner === session;
    if (kind === EXECUTIONS[0]) return true;
    return tasksOf(query) || marks(query);
  };
  await queries.invalidateQueries({ predicate: reread });
  for (const query of queries.getQueryCache().findAll({ predicate: reread }))
    keepNow(query.queryKey);
}

/** The user's answer went: the chat's tasks and the rail stop waiting at once, then read again. */
export const answeredNow = (queries: QueryClient, session: string, task: string) =>
  settleTaskNow(queries, session, task, "ready");

/** The user dismissed a chat question: the task finishes without flashing working state. */
export const dismissedNow = (queries: QueryClient, session: string, task: string) =>
  settleTaskNow(queries, session, task, "completed");

export const waitsOnHandOver = (task: TaskView) =>
  task.status === "waiting" && task.wait_reason === "sign-in";

/** The chat's hand-overs, oldest first, each with the call that started it, whatever its status. */
export function useHandOvers({
  sessionId,
  working,
}: {
  sessionId: string | null;
  working: boolean;
}): TaskView[] {
  const engine = useEngine();
  const open = useReachNow() === "open";
  const read = useQuery({
    queryKey: ["durable-tasks", sessionId, "hand-overs"],
    enabled: !!sessionId && open,
    queryFn: () => engine.request("task.list", { session_id: sessionId, hand_overs: true }),
    refetchInterval: (query) => {
      const tasks = query.state.data?.tasks ?? [];
      if (working || tasks.some(isLive)) return LIVE_EVERY_MS;
      return tasks.some(isWaiting) ? QUIET_EVERY_MS : false;
    },
  });
  const queries = useQueryClient();
  useEachEnding(
    () => void queries.invalidateQueries({ queryKey: ["durable-tasks", sessionId, "hand-overs"] }),
  );
  return (read.data?.tasks ?? []).filter((task) => !task.superseded);
}

export const waitsOnAnswer = (task: TaskView) =>
  task.status === "waiting" && task.wait_reason === "answer" && !task.superseded;

const CODING_JOB_WAIT = "coding-job";

/** Running, queued, or waiting on helpers or a provider; not on the user, held back or ended. */
export function jobWorks(tasks: TaskView[]): boolean {
  const job = tasks.find((task) => !task.parent_id);
  if (!job || job.held_line) return false;
  if (job.status === "ready" || job.status === "running") return true;
  const wait = job.wait_reason ?? "";
  return job.status === "waiting" && wait !== CODING_JOB_WAIT && WORKING_WAITS.has(wait);
}

/** The session's job waiting on the user, unless Forget everything holds it back. */
export function jobWaitsOnUser(tasks: TaskView[]): TaskView | null {
  const job = tasks.find((task) => !task.parent_id);
  if (!job || job.status !== "waiting" || job.superseded || job.held_line) return null;
  return needsTheRep(job.wait_reason) ? job : null;
}

/** Of `sessionIds`, those whose job waits on the user, from `useTasks`' lists without polling. */
export function useSessionsWaitingOnUser(sessionIds: readonly string[]): ReadonlySet<string> {
  const engine = useEngine();
  const reads = useQueries({
    queries: sessionIds.map((sessionId) => tasksQuery(engine, sessionId)),
  });
  return new Set(sessionIds.filter((_, i) => jobWaitsOnUser(reads[i]?.data?.tasks ?? [])));
}

function lineBetweenRuns(job: TaskView | null): string | null {
  return job?.status === "waiting" && job.wait_reason === "children"
    ? (job.status_line ?? null)
    : null;
}

export interface ChatJob {
  /** The session's latest top-level task; null before it has one. */
  task: TaskView | null;
  helpers: TaskView[];
  /** A run going in this window, or the job working as last read; a failed read counts as not. */
  working: boolean;
  line: string | null;
  /** What the chat is told while Forget everything holds the job back; null when nothing does. */
  held: string | null;
  /** Work can still be stopped while held back, or while a cloud effect awaits reconciliation. */
  canStop: boolean;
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
  const refresh = () => {
    // refetch() runs a disabled query too, and task.list with no session lists every task (#291).
    if (sessionId) void refetch();
  };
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
