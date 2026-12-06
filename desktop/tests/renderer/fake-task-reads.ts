// The engine's reads of its tasks, over a test's tasks: `task.list`'s scopes and `session.marks`.
import type { TaskView } from "../../src/contract/generated";

/** Every task, a session's, its latest top-level task with its subagents, the helpers of any of
 * its turns that asked the user to Take over (`handOvers`, each with the `started_by` the test
 * gave it), or one task with its subagents. */
export function listTasks(
  tasks: ReadonlyMap<string, TaskView>,
  {
    sessionId,
    latest,
    handOvers,
    taskId,
  }: { sessionId?: string | null; latest?: boolean; handOvers?: boolean; taskId?: string | null },
): TaskView[] {
  const all = [...tasks.values()];
  const tree = (id: string): TaskView[] => {
    const task = tasks.get(id);
    if (!task) return [];
    return [task, ...all.filter((t) => t.parent_id === id).flatMap((t) => tree(t.id))];
  };
  if (taskId) return tree(taskId);
  const listed = all.filter((task) => !sessionId || task.session_id === sessionId);
  if (handOvers && sessionId)
    return listed
      .filter((task) => !task.parent_id)
      .flatMap((turn) => tree(turn.id).filter((helper) => helper.id !== turn.id))
      .filter((helper) => !!helper.human_control);
  if (!latest || !sessionId) return listed;
  const root = listed.filter((task) => !task.parent_id).at(-1);
  return root ? tree(root.id) : [];
}

const ON_THE_REP = ["answer", "sign-in", "budget", "iterations", "reconciliation"];

/** Each session whose newest top-level task is unfinished, and whether it waits on the user. */
export function marksOf(
  tasks: ReadonlyMap<string, TaskView>,
): Record<string, "working" | "needs_you"> {
  const latest = new Map<string, TaskView>();
  for (const task of tasks.values()) if (!task.parent_id) latest.set(task.session_id, task);
  return Object.fromEntries(
    [...latest.values()]
      .filter((task) => ["ready", "running", "waiting"].includes(task.status))
      .map((task) => [
        task.session_id,
        task.status === "waiting" && ON_THE_REP.includes(task.wait_reason ?? "")
          ? "needs_you"
          : "working",
      ]),
  );
}
