// Internal accounting remains inspectable in developer task diagnostics outside chat.
import { act, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, shownCard } from "./open-main-window";

function withRoutine(engine: FakeEngine): void {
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
  const task = engine.tasks.get("task-acme");
  if (!task) throw new Error("The routine task is missing");
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "pipeline",
    origin: { kind: "routine", id: "pipeline" },
    title: "Pipeline review",
    communication: "Acme's mail is read.",
    scheduled_at: Math.floor(Date.now() / 1000),
    task,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    disposition: { kind: "active" },
  });
}

const COSTS = {
  model_billed_usd: 0.5,
  paid_tools_estimated_usd: 0.01,
  computer_estimated_usd: 0,
  reserved_or_uncertain_usd: 0.02,
  infrastructure_uncertain: false,
  pricing_configured: true,
  storage_month_estimated_usd: null,
  server_month_estimated_usd: null,
  input_tokens: 1200,
  cached_tokens: 300,
  output_tokens: 450,
  reasoning_tokens: 150,
  research_usage: [
    {
      provider: "scrapecreators",
      provider_units: 1,
      reserved_units: 2,
      estimated_usd: 0.01,
      rate_date: "2026-10-11",
    },
  ],
};

it("developer task diagnostics distinguish usage, estimates and reservations outside chat", async () => {
  const engine = new FakeEngine();
  withRoutine(engine);
  engine.handlers["cost.read"] = (_params, { answer }) => answer(COSTS);
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  const card = within(await shownCard("Pipeline review"));
  await user.click(card.getByText("Task details"));
  await user.click(await screen.findByText("Spending details"));
  const progress = screen.getByRole("region", { name: "Task progress" });
  for (const label of [
    "Recorded model usage",
    "Tokens",
    "Paid tool estimate",
    "Computer runtime estimate",
    "Reserved or unconfirmed",
  ])
    expect(within(progress).getByText(label)).toBeInTheDocument();
  expect(
    within(progress).getByText(/1,200 in · 300 cached · 450 out · 150 reasoning/),
  ).toBeInTheDocument();
  expect(within(progress).queryByRole("button", { name: "Use paid steps" })).toBeNull();
  expect(within(progress).getByText(/scrapecreators: 1 provider units/)).toBeInTheDocument();
  expect(within(progress).getByText(/2 reserved or unconfirmed units/)).toBeInTheDocument();
  expect(engine.calls).toContain("cost.read");
});

afterEach(() => vi.useRealTimers());

it("a failed read of the spending details waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  withRoutine(engine);
  engine.handlers["cost.read"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  const card = within(await shownCard("Pipeline review"));
  await user.click(card.getByText("Task details"));
  const progress = screen.getByRole("region", { name: "Task progress" });
  const failed = await within(progress).findByText(/Atlas couldn.t read the spending details/);
  const asked = () => engine.calls.filter((method) => method === "cost.read").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(30_000));
  expect(asked()).toBe(before);

  engine.handlers["cost.read"] = (_params, { answer }) => answer(COSTS);
  await user.click(
    within(failed.parentElement ?? failed).getByRole("button", { name: "Try again" }),
  );
  expect(await within(progress).findByText("Spending details")).toBeInTheDocument();
});
