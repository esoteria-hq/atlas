// A task's Subagents are listed by the short title Atlas gave each, not by their whole prompt.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, shownCard } from "./open-main-window";

const base = {
  wait_reason: null,
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  steps: [],
} satisfies Partial<TaskView>;

it("names each Subagent of a task by its title", async () => {
  const engine = new FakeEngine();
  const task: TaskView = {
    ...base,
    id: "task-acme",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status: "completed",
  };
  engine.tasks.set(task.id, task);
  engine.tasks.set("child", {
    ...base,
    id: "child",
    session_id: "child-session",
    instruction: "Find Acme's public pricing page and report every plan with its price and limits.",
    parent_id: task.id,
    subagent_type: "executor",
    description: "Acme's pricing",
    status: "completed",
  });
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "pipeline",
    origin: { kind: "routine", id: "pipeline" },
    title: "Pipeline review",
    communication: "Looking into Acme.",
    scheduled_at: Math.floor(Date.now() / 1000),
    task,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    disposition: { kind: "active" },
  });
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  const card = within(await shownCard("Pipeline review"));
  await user.click(card.getByText("Task details"));
  const subagents = await screen.findByRole("list", { name: "Subagents" });
  expect(within(subagents).getByText(/Acme's pricing/)).toBeInTheDocument();
  expect(within(subagents).queryByText(/public pricing page/)).toBeNull();
});

it("labels codeExplorer as Code explorer with a running and done summary", async () => {
  const engine = new FakeEngine();
  const task: TaskView = {
    ...base,
    id: "task-code",
    session_id: "code-session",
    instruction: "Refactor auth",
    parent_id: null,
    status: "running",
  };
  engine.tasks.set(task.id, task);
  engine.tasks.set("explorer", {
    ...base,
    id: "explorer",
    session_id: "explorer-session",
    instruction: "Map every caller of verifyToken across the repository.",
    parent_id: task.id,
    subagent_type: "codeExplorer",
    description: "Map verifyToken callers",
    status: "running",
  });
  engine.tasks.set("worker", {
    ...base,
    id: "worker",
    session_id: "worker-session",
    instruction: "Update unit tests for token expiry.",
    parent_id: task.id,
    subagent_type: "executor",
    description: "Update expiry tests",
    status: "completed",
    result: "Updated 4 expiry assertions.",
  });
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "code-work",
    origin: { kind: "routine", id: "code-work" },
    title: "Refactor auth",
    communication: "Working on auth.",
    scheduled_at: Math.floor(Date.now() / 1000),
    task,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    disposition: { kind: "active" },
  });
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  const card = within(await shownCard("Refactor auth"));
  await user.click(card.getByText("Task details"));
  expect(await screen.findByText("Subagents · 2 · 1 working · 1 done")).toBeInTheDocument();
  const subagents = await screen.findByRole("list", { name: "Subagents" });
  expect(within(subagents).getByText("Map verifyToken callers")).toBeInTheDocument();
  expect(within(subagents).getByText("Code explorer")).toBeInTheDocument();
  expect(within(subagents).getByText("Executor")).toBeInTheDocument();
  expect(within(subagents).getByText("Updated 4 expiry assertions.")).toBeInTheDocument();
  expect(within(subagents).queryByText(/Map every caller of verifyToken/)).toBeNull();
});
