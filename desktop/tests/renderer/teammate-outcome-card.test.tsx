// In-chat Teammate Outcome cards: metric confirmation, plan/change/budget approval with budget
// override and superseded handling, complete/stop cards, transcript placement, and integration.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TeammateOutcomeCardView, TeammateOutcomeView } from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  placeTeammateOutcomeCards,
  TeammateOutcomeCards,
} from "../../src/renderer/app/cards/TeammateOutcomeCard";
import type { TranscriptMessage } from "../../src/renderer/store/chat";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

function makeOutcome(overrides: Partial<TeammateOutcomeView> = {}): TeammateOutcomeView {
  return {
    id: "out_1",
    teammate_id: "tm_growth",
    session_id: "session-growth",
    title: "Book 15 first meetings",
    goal: "Book 15 qualified first meetings this month",
    metric_name: "Qualified first meetings",
    unit: "meetings",
    cadence: "weekly",
    direction: "up",
    baseline: 4,
    latest_value: 11,
    target: 15,
    info: "Tracking HubSpot stage 1 demos",
    status: "running",
    revision: 2,
    budget_period: "monthly",
    budget_usd: 25,
    tasks: [],
    readings: [],
    spend: {
      period: "monthly",
      limit_usd: 25,
      period_spent_usd: 6.5,
      total_spent_usd: 6.5,
      exceeded: false,
    },
    pending_approval: null,
    report_routine_id: null,
    started_at: 1_750_000_000,
    completed_at: null,
    created_at: 1_750_000_000,
    updated_at: 1_750_000_100,
    ...overrides,
  };
}

function makeCard(overrides: Partial<TeammateOutcomeCardView> = {}): TeammateOutcomeCardView {
  return {
    id: "oc_1",
    outcome_id: "out_1",
    teammate_id: "tm_growth",
    session_id: "session-growth",
    kind: "metric",
    revision: 1,
    state: "pending",
    title: "Book 15 first meetings",
    goal: "Book 15 qualified first meetings this month",
    metric_name: "Qualified first meetings",
    unit: "meetings",
    cadence: "weekly",
    direction: "up",
    baseline: 4,
    target: 15,
    budget_period: "none",
    budget_usd: null,
    tasks: [],
    note: "",
    previous: null,
    created_at: 1_750_000_010,
    resolved_at: null,
    ...overrides,
  };
}

function renderCards(
  ui: ReactNode,
  onceImpl?: (method: string, params: unknown) => Promise<unknown>,
) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator("home");
  const once = vi.fn(
    onceImpl ??
      (async () => ({
        result: "approved",
        outcome: makeOutcome(),
      })),
  );
  const client = { once } as unknown as EngineClient;
  const user = userEvent.setup();
  const view = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...view, user, once };
}

describe("TeammateOutcomeCards", () => {
  it("renders a pending metric proposal card and sends teammate.outcome_answer_metric on Track goal / Dismiss", async () => {
    const card = makeCard({
      id: "oc_metric",
      kind: "metric",
      state: "pending",
      baseline: null,
      cadence: "daily",
    });
    const { user, once } = renderCards(<TeammateOutcomeCards cards={[card]} />);

    expect(screen.getByText("Qualified first meetings")).toBeVisible();
    expect(screen.getByText("Measuring baseline…")).toBeVisible();
    expect(screen.getByText("Daily")).toBeVisible();
    expect(screen.getByText("Pending")).toBeVisible();

    const trackBtn = screen.getByRole("button", { name: "Track goal" });
    expect(trackBtn).toHaveAttribute("data-variant", "primary");
    await user.click(trackBtn);
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("teammate.outcome_answer_metric", {
        outcome_id: "out_1",
        answer: "track",
      });
    });

    const dismissBtn = screen.getByRole("button", { name: "Dismiss" });
    expect(dismissBtn).toHaveAttribute("data-variant", "quiet");
    await user.click(dismissBtn);
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("teammate.outcome_answer_metric", {
        outcome_id: "out_1",
        answer: "dismiss",
      });
    });
  });

  it("renders resolved metric cards as Tracking or Dismissed with no action buttons", () => {
    const { unmount } = renderCards(
      <TeammateOutcomeCards cards={[makeCard({ kind: "metric", state: "approved" })]} />,
    );
    expect(screen.getByText("Tracking")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Track goal" })).toBeNull();
    unmount();

    renderCards(<TeammateOutcomeCards cards={[makeCard({ kind: "metric", state: "declined" })]} />);
    expect(screen.getByText("Dismissed")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
  });

  it("renders a pending plan card with ROI tasks, previous strike-through diff, custom budget override, and approval RPC", async () => {
    const card = makeCard({
      id: "oc_plan",
      kind: "change",
      revision: 3,
      state: "pending",
      title: "Book 20 first meetings",
      goal: "Book 20 qualified first meetings this month",
      baseline: 4,
      target: 20,
      budget_period: "monthly",
      budget_usd: 15,
      tasks: [
        {
          title: "Warm up stalled leads",
          expected_effect: "+6 meetings from recent inbound replies",
          estimated_usd: 4.5,
          status: "todo",
        },
        {
          title: "Follow up webinar attendees",
          expected_effect: "+5 meetings from Q4 signups",
          estimated_usd: 6,
          status: "todo",
        },
      ],
      previous: {
        title: "Book 15 first meetings",
        goal: "Book 15 qualified first meetings this month",
        target: 15,
        direction: "up",
        budget_period: "monthly",
        budget_usd: 10,
      },
    });
    const { user, once } = renderCards(<TeammateOutcomeCards cards={[card]} />);

    expect(screen.getByText("Book 15 first meetings")).toHaveClass("line-through");
    expect(screen.getByText("Book 20 first meetings")).toBeVisible();
    expect(screen.getByText("15 meetings")).toHaveClass("line-through");
    expect(screen.getByText("20 meetings")).toBeVisible();
    expect(screen.getByText("Warm up stalled leads")).toBeVisible();
    expect(screen.getByText("~$4.50")).toBeVisible();

    await user.click(screen.getByRole("radio", { name: "Lifetime" }));
    const usdInput = screen.getByRole("spinbutton", { name: "Budget amount in USD" });
    await user.clear(usdInput);
    await user.type(usdInput, "42");

    await user.click(screen.getByRole("button", { name: "Approve change" }));
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("teammate.outcome_decide_plan", {
        outcome_id: "out_1",
        revision: 3,
        decision: "approve",
        budget_period: "lifetime",
        budget_usd: 42,
      });
    });
  });

  it("handles a superseded response cleanly by switching to Replaced by a newer proposal", async () => {
    const card = makeCard({
      id: "oc_stale",
      kind: "plan",
      revision: 2,
      state: "pending",
      budget_period: "none",
      budget_usd: null,
    });
    const { user } = renderCards(<TeammateOutcomeCards cards={[card]} />, async () => ({
      result: "superseded",
      outcome: makeOutcome({ revision: 3 }),
    }));

    await user.click(screen.getByRole("button", { name: "Start Outcome" }));
    expect(await screen.findByText("Superseded")).toBeVisible();
    expect(screen.getByText("Replaced by a newer proposal")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Start Outcome" })).toBeNull();
  });

  it("renders complete and stop cards with appropriate copy and actions", async () => {
    const completeCard = makeCard({
      id: "oc_complete",
      kind: "complete",
      revision: 4,
      state: "pending",
      baseline: 4,
      target: 15,
    });
    const { user, once, unmount } = renderCards(
      <TeammateOutcomeCards
        cards={[completeCard]}
        activeOutcome={makeOutcome({ id: "out_1", latest_value: 16 })}
      />,
    );

    expect(screen.getByText("Mark as complete: Book 15 first meetings")).toBeVisible();
    expect(screen.getByText("16 meetings")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Mark as complete" }));
    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("teammate.outcome_decide_plan", {
        outcome_id: "out_1",
        revision: 4,
        decision: "approve",
      });
    });
    unmount();

    const stopCard = makeCard({
      id: "oc_stop",
      kind: "stop",
      revision: 5,
      state: "pending",
    });
    const second = renderCards(<TeammateOutcomeCards cards={[stopCard]} />);
    expect(screen.getByText("Stop tracking: Book 15 first meetings")).toBeVisible();
    expect(screen.getByText("Stops work on this Outcome.")).toBeVisible();
    const stopBtn = second.getByRole("button", { name: "Stop tracking" });
    expect(stopBtn).toHaveAttribute("data-variant", "deny");
    await second.user.click(stopBtn);
    await waitFor(() => {
      expect(second.once).toHaveBeenCalledWith("teammate.outcome_decide_plan", {
        outcome_id: "out_1",
        revision: 5,
        decision: "approve",
      });
    });
  });

  it("surfaces inline CardProblem when RPC fails", async () => {
    const card = makeCard({ id: "oc_err", kind: "metric", state: "pending" });
    const { user } = renderCards(<TeammateOutcomeCards cards={[card]} />, async () => {
      throw new Error("Engine offline");
    });

    await user.click(screen.getByRole("button", { name: "Track goal" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Engine offline");
  });

  it("never renders strike-through diffs on initial plan cards or unset previous targets", () => {
    const planCard = makeCard({
      id: "oc_initial_plan",
      kind: "plan",
      revision: 2,
      state: "pending",
      baseline: 4,
      target: 15,
      budget_period: "monthly",
      budget_usd: 20,
      previous: {
        title: "Book 15 first meetings",
        goal: "Book 15 qualified first meetings this month",
        target: null,
        direction: "up",
        budget_period: "none",
        budget_usd: null,
      },
    });
    const { container, unmount } = renderCards(<TeammateOutcomeCards cards={[planCard]} />);

    expect(container.querySelectorAll(".line-through")).toHaveLength(0);
    expect(screen.queryByText("Budget")).toBeNull();
    expect(screen.getByText("15 meetings")).toBeVisible();
    unmount();

    const changeWithUnsetTarget = makeCard({
      id: "oc_change_unset_target",
      kind: "change",
      revision: 3,
      state: "pending",
      baseline: 4,
      target: 15,
      budget_period: "monthly",
      budget_usd: 20,
      previous: {
        title: "Book 15 first meetings",
        goal: "Book 15 qualified first meetings this month",
        target: null,
        direction: "up",
        budget_period: "monthly",
        budget_usd: 10,
      },
    });
    const second = renderCards(<TeammateOutcomeCards cards={[changeWithUnsetTarget]} />);
    const struck = Array.from(second.container.querySelectorAll(".line-through")).map(
      (el) => el.textContent,
    );
    expect(struck).toEqual(["$10.00 / month"]);
    expect(struck).not.toContain("Pending");
  });

  it("shows an inline error when approving a capped plan with 0 or empty USD", async () => {
    const card = makeCard({
      id: "oc_zero_budget",
      kind: "plan",
      revision: 2,
      state: "pending",
      budget_period: "monthly",
      budget_usd: 20,
    });
    const { user, once } = renderCards(<TeammateOutcomeCards cards={[card]} />);

    const usdInput = screen.getByRole("spinbutton", { name: "Budget amount in USD" });
    await user.clear(usdInput);
    await user.type(usdInput, "0");
    await user.click(screen.getByRole("button", { name: "Start Outcome" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter an amount above $0, or choose No cap.",
    );
    expect(once).not.toHaveBeenCalled();

    await user.clear(usdInput);
    await user.click(screen.getByRole("button", { name: "Start Outcome" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter an amount above $0, or choose No cap.",
    );
    expect(once).not.toHaveBeenCalled();
  });
});

describe("placeTeammateOutcomeCards", () => {
  const userMessage = (id: string, sec: number): TranscriptMessage => ({
    id,
    role: "rep",
    text: "Start an outcome",
    messageId: 1,
    compacted: false,
    sentAt: sec * 1000,
    files: [],
  });
  const atlas = (id: string, sec: number): TranscriptMessage => ({
    id,
    role: "atlas",
    parts: [{ kind: "text", text: "Proposed metric" }],
    status: "complete",
    error: null,
    note: null,
    thought: null,
    thoughts: [],
    thoughtSeconds: null,
    thoughtStartedAt: null,
    sentAt: sec * 1000,
    changedAt: sec * 1000,
    rating: null,
    callIds: [],
    waiting: null,
    handoff: null,
  });

  it("places cards under matching assistant replies and trailing when after the latest prompt", () => {
    const messages = [userMessage("r1", 100), atlas("a1", 105), userMessage("r2", 200)];
    const cards = [
      makeCard({ id: "oc_a", created_at: 102 }),
      makeCard({ id: "oc_b", created_at: 202 }),
    ];

    const placed = placeTeammateOutcomeCards(messages, cards);
    expect(placed.byReplyId.get("a1")?.map((c) => c.id)).toEqual(["oc_a"]);
    expect(placed.trailing.map((c) => c.id)).toEqual(["oc_b"]);
  });
});

describe("Teammate chat integration", () => {
  it("mounts inline Outcome cards in a Teammate chat and updates header pill on approval", async () => {
    const engine = new FakeEngine();
    const nowSec = Math.floor(Date.now() / 1000);
    engine.teammates.teammates.push({
      id: "tm_growth",
      name: "Growth",
      label: "Sales",
      description: "Drives pipeline.",
      avatar_color: "cobalt",
      avatar_shape: "circle",
      is_primary: false,
      hidden: false,
      pinned: false,
      session_id: "session-growth",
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
      active_outcome: {
        id: "out_1",
        title: "Book 15 first meetings",
        metric_name: "Qualified first meetings",
        unit: "meetings",
        direction: "up",
        status: "proposed",
        baseline: 4,
        latest_value: null,
        target: null,
        spend: {
          period: "none",
          limit_usd: null,
          period_spent_usd: 0,
          total_spent_usd: 0,
          exceeded: false,
        },
        has_pending_approval: true,
      },
    });
    engine.teammates.outcomes.set("tm_growth", {
      outcome: makeOutcome({
        status: "proposed",
        target: null,
        latest_value: null,
        budget_period: "none",
        budget_usd: null,
      }),
      recent: [],
      cards: [
        makeCard({
          id: "oc_live_1",
          kind: "metric",
          state: "pending",
          created_at: nowSec + 1,
        }),
      ],
    });
    engine.seed(
      "session-growth",
      [
        ["rep", "Help me book 15 meetings this month"],
        ["atlas", "Let us start by confirming the metric to track."],
      ],
      "Growth",
    );
    const stored = engine.stored.get("session-growth");
    if (stored) stored.teammateId = "tm_growth";

    const { user } = await openMainWindow({ engine });
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    const team = await within(rail).findByRole("list", { name: "Team" });
    await user.click(within(team).getByRole("button", { name: "Growth" }));

    const headerPill = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-teammate-outcome-status]");
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(headerPill).toHaveTextContent("Outcome waiting");

    const cardEl = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-teammate-outcome-card]");
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    await user.click(within(cardEl).getByRole("button", { name: "Track goal" }));

    await waitFor(() => {
      expect(engine.paramsSent("teammate.outcome_answer_metric")).toEqual([
        expect.objectContaining({ outcome_id: "out_1", answer: "track" }),
      ]);
    });
    expect(await within(cardEl).findByText("Tracking")).toBeVisible();
  });
});
