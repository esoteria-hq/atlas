// Internal accounting remains inspectable in developer task diagnostics outside chat.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, shownCard } from "./open-main-window";

it("developer task diagnostics distinguish usage, estimates and reservations outside chat", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("task-acme", {
    id: "task-acme",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "Done",
    stop_requested: false,
    iterations: 2,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
    steps: [],
    todos: {
      offset: 0,
      revision: 1,
      total: 1,
      counts: { completed: 1 },
      next_offset: null,
      items: [{ id: "read", text: "Read Acme's mail", status: "completed", note: "" }],
    },
  });
  engine.handlers["cost.read"] = (_params, { answer }) =>
    answer({
      model_billed_usd: 0.5,
      paid_tools_estimated_usd: 0.01,
      computer_estimated_usd: 0,
      reserved_or_uncertain_usd: 0.02,
      infrastructure_uncertain: false,
      pricing_configured: true,
      storage_month_estimated_usd: null,
      server_month_estimated_usd: null,
      research_usage: [
        {
          provider: "scrapecreators",
          provider_units: 1,
          reserved_units: 2,
          estimated_usd: 0.01,
          rate_date: "2026-10-11",
        },
      ],
    });
  const task = engine.tasks.get("task-acme");
  if (!task) throw new Error("The routine task is missing");
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "pipeline",
    origin: { kind: "routine", id: "pipeline" },
    title: "Pipeline review",
    communication: "Acme's mail is read.",
    // Made today: Home's Today's output lists only today's work.
    scheduled_at: Math.floor(Date.now() / 1000),
    task,
    files: [],
    followups: [],
    discussion: [],
  });
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  // Under the routine's result card on Home, folded away.
  const card = within(await shownCard("Pipeline review"));
  await user.click(card.getByText("Task details"));
  await user.click(await screen.findByText("Spending details"));
  const progress = screen.getByRole("region", { name: "Task progress" });
  for (const label of [
    "Recorded model usage",
    "Paid tool estimate",
    "Computer runtime estimate",
    "Reserved or unconfirmed",
  ])
    expect(within(progress).getByText(label)).toBeInTheDocument();
  expect(within(progress).queryByRole("button", { name: "Use paid steps" })).toBeNull();
  expect(within(progress).getByText(/scrapecreators: 1 provider units/)).toBeInTheDocument();
  expect(within(progress).getByText(/2 reserved or unconfirmed units/)).toBeInTheDocument();
  expect(engine.calls).toContain("cost.read");
});
