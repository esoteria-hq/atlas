// Teammate Details bento Outcome card: empty state + starter goal submission, running state with
// trend chart, spend and budget editing, paused_budget resume, mark complete, and confirmed stop.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { TeammateOutcomeView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

function makeRunningOutcome(overrides: Partial<TeammateOutcomeView> = {}): TeammateOutcomeView {
  return {
    id: "out_run_1",
    teammate_id: "tm_ops",
    session_id: "session-ops",
    title: "Cut CI time under 5 minutes",
    goal: "Reduce median CI duration from 11 minutes to under 5 minutes",
    metric_name: "Median CI time",
    unit: "minutes",
    cadence: "daily",
    direction: "down",
    baseline: 11,
    latest_value: 6.5,
    target: 5,
    info: "Measured across main branch runs",
    status: "running",
    revision: 2,
    budget_period: "monthly",
    budget_usd: 20,
    tasks: [
      {
        title: "Cache dependency layers",
        expected_effect: "Cuts 3.5 min per run",
        estimated_usd: 2.5,
        status: "done",
      },
      {
        title: "Shard slowest renderer suite",
        expected_effect: "Cuts 2.0 min per run",
        estimated_usd: 4,
        status: "working",
      },
    ],
    readings: [
      { id: "or_1", observed_at: 1_750_000_000, value: 11, note: "Baseline" },
      { id: "or_2", observed_at: 1_750_086_400, value: 9.5, note: "" },
      { id: "or_3", observed_at: 1_750_172_800, value: 7.5, note: "" },
      { id: "or_4", observed_at: 1_750_259_200, value: 6.5, note: "After cache" },
    ],
    spend: {
      period: "monthly",
      limit_usd: 20,
      period_spent_usd: 6.25,
      total_spent_usd: 8.5,
      exceeded: false,
    },
    pending_approval: null,
    report_routine_id: "rt_1",
    started_at: 1_750_000_000,
    completed_at: null,
    created_at: 1_750_000_000,
    updated_at: 1_750_259_200,
    ...overrides,
  };
}

function seedOpsTeammate(engine: FakeEngine, outcome: TeammateOutcomeView | null = null) {
  engine.teammates.teammates.push({
    id: "tm_ops",
    name: "Ops",
    label: "Engineering",
    description: "Keeps builds fast.",
    avatar_color: "cobalt",
    avatar_shape: "circle",
    is_primary: false,
    hidden: false,
    pinned: false,
    session_id: "session-ops",
    model_override: null,
    effort_override: null,
    created_by_teammate_id: null,
    created_at: 0,
    updated_at: 0,
    memory_count: 0,
    routine_count: 0,
    working: false,
    waiting_count: 0,
    last_activity_at: null,
    active_outcome: outcome
      ? {
          id: outcome.id,
          title: outcome.title,
          metric_name: outcome.metric_name,
          unit: outcome.unit,
          direction: outcome.direction,
          status: outcome.status,
          baseline: outcome.baseline ?? null,
          latest_value: outcome.latest_value ?? null,
          target: outcome.target ?? null,
          spend: outcome.spend,
          has_pending_approval: outcome.status === "proposed" || outcome.pending_approval != null,
        }
      : null,
  });
  engine.teammates.outcomes.set("tm_ops", {
    outcome,
    recent: [],
    cards: [],
  });
  engine.seed("session-ops", [["rep", "How are builds looking?"]], "Ops");
  const stored = engine.stored.get("session-ops");
  if (stored) stored.teammateId = "tm_ops";
}

async function openAboutOps(engine: FakeEngine) {
  const { user } = await openMainWindow({ engine });
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  const team = await within(rail).findByRole("list", { name: "Team" });
  await user.click(within(team).getByRole("button", { name: "Ops" }));
  await user.click(await screen.findByRole("button", { name: "About Ops" }));
  const dialog = await screen.findByRole("dialog", { name: "About Ops" });
  const card = await waitFor(() => {
    const found = dialog.querySelector<HTMLElement>('[data-bento-card="outcome"]');
    expect(found).not.toBeNull();
    return found as HTMLElement;
  });
  return { user, dialog, card };
}

describe("TeammateOutcomeSection", () => {
  it("renders empty state with no primary button at rest, fills starter goal, starts Outcome, and closes modal", async () => {
    const engine = new FakeEngine();
    seedOpsTeammate(engine, null);

    const { user, dialog, card } = await openAboutOps(engine);
    expect(within(card).queryByRole("button", { name: "Start in chat" })).toBeNull();
    expect(dialog.querySelectorAll(".btn-primary:not(.btn-icon)")).toHaveLength(1);

    await user.click(within(card).getByRole("button", { name: "Set an Outcome" }));
    await user.click(within(card).getByRole("button", { name: "Cut CI time under 5 minutes" }));
    expect(within(card).getByRole("textbox", { name: "Outcome goal" })).toHaveValue(
      "Cut CI time under 5 minutes",
    );

    await user.click(within(card).getByRole("button", { name: "Start in chat" }));
    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_start")).toEqual([
        expect.objectContaining({
          teammate_id: "tm_ops",
          goal: "Cut CI time under 5 minutes",
        }),
      ]);
    });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "About Ops" })).toBeNull());
  });

  it("renders active running Outcome with downward progress, SVG chart, spend, ROI tasks, and Mark complete", async () => {
    const engine = new FakeEngine();
    seedOpsTeammate(engine, makeRunningOutcome());

    const { user, dialog, card } = await openAboutOps(engine);
    expect(dialog.querySelectorAll(".btn-primary:not(.btn-icon)")).toHaveLength(1);

    expect(within(card).getByText("Running")).toBeVisible();
    expect(within(card).getByText("Cut CI time under 5 minutes")).toBeVisible();
    expect(within(card).getByText("Measured across main branch runs")).toBeVisible();
    expect(card.querySelector("[data-outcome-now]")).toHaveTextContent("6.5 minutes");
    expect(card.querySelector("[data-outcome-progress]")).toHaveTextContent("75%");
    expect(within(card).getByText("Down 4.5 minutes")).toBeVisible();
    expect(card.querySelector('[data-outcome-chart="bar"]')).not.toBeNull();
    expect(within(card).getByText("$6.25")).toBeVisible();
    expect(within(card).getByText("$20.00")).toBeVisible();
    expect(within(card).getByText("($8.50 total)")).toBeVisible();
    expect(within(card).getByText("Cache dependency layers")).toBeVisible();
    expect(within(card).getByText("Shard slowest renderer suite")).toBeVisible();

    await user.click(within(card).getByRole("button", { name: "Mark complete" }));
    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_stop")).toEqual([
        expect.objectContaining({ outcome_id: "out_run_1", mode: "complete" }),
      ]);
    });
    expect(await within(dialog).findByRole("button", { name: /Past Outcomes · 1/ })).toBeVisible();
  });

  it("shows paused_budget banner and resumes after raising budget inline", async () => {
    const engine = new FakeEngine();
    seedOpsTeammate(
      engine,
      makeRunningOutcome({
        status: "paused_budget",
        budget_period: "lifetime",
        budget_usd: 5,
        spend: {
          period: "lifetime",
          limit_usd: 5,
          period_spent_usd: 5.4,
          total_spent_usd: 5.4,
          exceeded: true,
        },
      }),
    );

    const { user, card } = await openAboutOps(engine);
    expect(within(card).getByText("Paused · budget")).toBeVisible();
    expect(within(card).getByText("Budget reached. Raise the budget to resume.")).toBeVisible();

    await user.click(within(card).getByRole("button", { name: "Raise budget" }));
    const usdInput = within(card).getByRole("spinbutton", { name: "Budget amount in USD" });
    await user.clear(usdInput);
    await user.type(usdInput, "25");
    await user.click(within(card).getByRole("button", { name: "Save budget" }));

    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_update_budget")).toEqual([
        expect.objectContaining({
          outcome_id: "out_run_1",
          budget_period: "lifetime",
          budget_usd: 25,
        }),
      ]);
    });
    expect(await within(card).findByText("Running")).toBeVisible();
  });

  it("requires AlertDialog confirmation before stopping an active Outcome", async () => {
    const engine = new FakeEngine();
    seedOpsTeammate(engine, makeRunningOutcome());

    const { user, card } = await openAboutOps(engine);
    await user.click(within(card).getByRole("button", { name: "Stop tracking" }));

    const confirmDialog = await screen.findByRole("alertdialog");
    expect(
      within(confirmDialog).getByText("Stop tracking Cut CI time under 5 minutes?"),
    ).toBeVisible();
    expect(engine.paramsSent("teammate.outcome_stop")).toEqual([]);

    await user.click(within(confirmDialog).getByRole("button", { name: "Stop tracking" }));
    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_stop")).toEqual([
        expect.objectContaining({ outcome_id: "out_run_1", mode: "stop" }),
      ]);
    });
  });

  it("shows an inline error instead of silently doing nothing when saving a 0 or empty capped budget", async () => {
    const engine = new FakeEngine();
    seedOpsTeammate(engine, makeRunningOutcome());

    const { user, card } = await openAboutOps(engine);
    await user.click(within(card).getByRole("button", { name: "Adjust budget" }));

    const usdInput = within(card).getByRole("spinbutton", { name: "Budget amount in USD" });
    await user.clear(usdInput);
    await user.type(usdInput, "0");
    await user.click(within(card).getByRole("button", { name: "Save budget" }));

    expect(within(card).getByRole("alert")).toHaveTextContent(
      "Enter an amount above $0, or choose No cap.",
    );
    expect(engine.paramsSent("teammate.outcome_update_budget")).toEqual([]);

    await user.clear(usdInput);
    await user.click(within(card).getByRole("button", { name: "Save budget" }));
    expect(within(card).getByRole("alert")).toHaveTextContent(
      "Enter an amount above $0, or choose No cap.",
    );
    expect(engine.paramsSent("teammate.outcome_update_budget")).toEqual([]);

    await user.type(usdInput, "30");
    expect(within(card).queryByRole("alert")).toBeNull();
    await user.click(within(card).getByRole("button", { name: "Save budget" }));

    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_update_budget")).toEqual([
        expect.objectContaining({
          outcome_id: "out_run_1",
          budget_period: "monthly",
          budget_usd: 30,
        }),
      ]);
    });
  });
});
