// A step a stop or failure cut off reads as cut off, not as still going.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskStepView, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, shownCard } from "./open-main-window";

const step = {
  call_id: "c1",
  name: "calendar_events",
  doing: "Checking your calendar",
  did: "Checked your calendar",
  status: "started",
  summary: "",
} satisfies TaskStepView;

async function stepsOf(status: TaskView["status"]) {
  const engine = new FakeEngine();
  const task: TaskView = {
    id: "task-acme",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status,
    wait_reason: null,
    result: "",
    stop_requested: status === "stopped",
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
    steps: [step],
  };
  engine.tasks.set(task.id, task);
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "pipeline",
    origin: { kind: "routine", id: "pipeline" },
    title: "Pipeline review",
    communication: "Looking into Acme.",
    // Made today: Home's Today's output lists only today's work.
    scheduled_at: Math.floor(Date.now() / 1000),
    task,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
  });
  // Task details shows in developer mode.
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  // On Home its row opens in place, the row growing into its body (FIX-SPEC F9).
  const card = within(await shownCard("Pipeline review"));
  await user.click(card.getByText("Task details"));
  return within(await screen.findByRole("list", { name: "Recorded task steps" }));
}

it("reads a step a stop cut off as stopped", async () => {
  const steps = await stepsOf("stopped");
  expect(steps.getByText("Checking your calendar (stopped)")).toBeInTheDocument();
});

it("reads a step a failure cut off as one that may not have finished", async () => {
  const steps = await stepsOf("failed");
  expect(steps.getByText("Checking your calendar (it may not have finished)")).toBeInTheDocument();
});
