import type {
  CanStart,
  ConnectorView,
  SkillView,
  TaskView,
} from "../../../desktop/src/contract/generated";

type State = Pick<TaskView, "status" | "wait_reason" | "stop_requested">;
export function taskAction(task: State) {
  if (task.stop_requested) return null;
  if (task.status === "failed") return "Try again";
  if (
    task.status === "waiting" &&
    (task.wait_reason === "check-in" || task.wait_reason === "budget")
  )
    return "Keep going";
  return null;
}
const waits: Record<string, string> = {
  answer: "Waiting for your answer",
  question: "Waiting for your answer",
  approval: "Waiting for your approval",
  "sign-in": "Waiting for you to sign in",
  budget: "Paused at its spending limit",
  "check-in": "Checking in",
  reconciliation: "Check what went through",
  children: "Waiting for helpers",
  "routine-pause": "Routine paused",
};
export function taskStatus(task: State) {
  switch (task.status) {
    case "completed":
      return "Completed";
    case "stopped":
      return "Stopped";
    case "failed":
      return "Couldn’t finish";
  }
  if (task.stop_requested) return "Stopping";
  if (task.status === "waiting")
    return waits[task.wait_reason ?? ""] ?? "Waiting";
  return task.status === "running" ? "Working" : "Ready";
}
export const ongoing = (t: State) =>
  t.status === "ready" || t.status === "running" || t.status === "waiting";

type App = Pick<
  ConnectorView,
  "id" | "name" | "shelf" | "offered" | "connections"
>;
type Starter = Pick<CanStart, "skill" | "app" | "needs">;
type Skill = Pick<SkillView, "name" | "problem" | "enabled">;

function matches(app: App, needs: CanStart["needs"]) {
  if (needs === "marketing")
    return (
      app.id === "x" ||
      app.id === "linkedin_publish" ||
      (app.shelf === "outreach" && app.id !== "twilio")
    );
  return needs === app.shelf;
}
export function starterLibrary<T extends Starter>(
  rows: readonly T[],
  skills: Skill[],
  apps: App[],
) {
  const enabled = new Set(
    skills.filter((s) => s.enabled && !s.problem).map((s) => s.name),
  );
  return rows.flatMap((start) => {
    if (!enabled.has(start.skill)) return [];
    if (!start.app && !start.needs)
      return [{ start, requires: null as string | null }];
    const possible = apps.filter(
      (c) =>
        (c.offered || c.connections.length > 0) &&
        (start.app ? c.id === start.app : matches(c, start.needs)),
    );
    if (start.app && !possible.length) return [];
    const connected = possible.some((c) =>
      c.connections.some((a) => a.state === "connected"),
    );
    return [
      {
        start,
        requires: connected ? null : (possible[0]?.name ?? start.needs),
      },
    ];
  });
}
