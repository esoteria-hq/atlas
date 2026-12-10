// An approval card a routine or Atlas's own work prepared is never hidden.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard, ExecutionCard, NotificationTarget } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo, shownCard, rowOf } from "./open-main-window";

function finishedWith(
  engine: FakeEngine,
  id: string,
  title: string,
  draft: ApprovalCard,
  origin: ExecutionCard["origin"],
  more: Partial<ExecutionCard> = {},
) {
  const owned = { ...structuredClone(draft), execution_id: id };
  engine.waiting(owned);
  atlasWork(
    engine,
    id,
    {
      routine_id: origin.kind === "routine" ? origin.id : null,
      origin,
      title,
      reviews: [owned],
      ...more,
    },
    { result: "Three quiet deals; a follow-up waits for your yes." },
  );
}

const SAM_DRAFT: ApprovalCard = {
  ...PRICING_DRAFT,
  id: "draft-2",
  session_id: "event-sam",
  summary: "Email to sam@globex.com: Renewal",
  body: {
    kind: "email.send",
    email: {
      to: ["sam@globex.com"],
      cc: [],
      bcc: [],
      subject: "Renewal",
      body: "Hi Sam,\n\nHere is the renewal.",
      thread_id: null,
    },
  },
  proposed_at: 1800000006,
};

const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));

it("a completed routine result's pending review shows on Needs you and in the rail once, and Home counts it", async () => {
  const engine = new FakeEngine();
  finishedWith(engine, "monday-run", "Monday pipeline", PRICING_DRAFT, {
    kind: "routine",
    id: "pipeline",
  });
  const { user } = await openMainWindow({ engine });

  expect(await rail().findByRole("button", { name: "Needs you, 1" })).toBeInTheDocument();
  expect(
    screen.getByText(/^Atlas is (stopped on|waiting on your yes for) 1 thing/),
  ).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: PRICING_DRAFT.summary })).not.toBeInTheDocument();
  expect(screen.queryByText(/Atlas needs your input/)).not.toBeInTheDocument();

  await railTo(user, /^Needs you/);
  expect(await screen.findByRole("region", { name: PRICING_DRAFT.summary })).toBeVisible();
  expect(screen.getAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(1);
});

it("Needs you shows every Atlas card's review on its own: the lit one open, the next a line", async () => {
  const engine = new FakeEngine();
  finishedWith(engine, "pricing", "Pricing follow-up", PRICING_DRAFT, {
    kind: "event",
    id: "pricing-change",
  });
  finishedWith(engine, "renewal", "Renewal follow-up", SAM_DRAFT, {
    kind: "event",
    id: "renewal-change",
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const needs = within(await screen.findByRole("region", { name: "What needs you" }));
  expect(await needs.findByRole("region", { name: SAM_DRAFT.summary })).toBeVisible();
  expect(needs.getByRole("button", { name: rowOf(PRICING_DRAFT.summary) })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Pricing follow-up" })).not.toBeInTheDocument();
  expect(rail().getByRole("button", { name: "Needs you, 2" })).toBeInTheDocument();
});

it("a work's result leaves Home once the rep decided the approval card it prepared", async () => {
  const engine = new FakeEngine();
  finishedWith(
    engine,
    "intro-run",
    "An intro to Nina is ready",
    PRICING_DRAFT,
    { kind: "routine", id: "prospects" },
    { communication: "Nina leads sales at Fabrikam. The intro waits for your Send." },
  );
  await openMainWindow({ engine });
  expect(await screen.findByText("An intro to Nina is ready")).toBeInTheDocument();

  act(() => engine.settleCard(PRICING_DRAFT.id, "sent"));

  await waitFor(() =>
    expect(screen.queryByText("An intro to Nina is ready")).not.toBeInTheDocument(),
  );
});

it("a work's result stays on Home while the email it prepared failed to send", async () => {
  const engine = new FakeEngine();
  finishedWith(
    engine,
    "intro-run",
    "An intro to Nina is ready",
    PRICING_DRAFT,
    { kind: "routine", id: "prospects" },
    { communication: "Nina leads sales at Fabrikam. The intro waits for your Send." },
  );
  await openMainWindow({ engine });
  expect(await screen.findByText("An intro to Nina is ready")).toBeInTheDocument();

  act(() => engine.settleCard(PRICING_DRAFT.id, "failed", "Gmail refused it."));

  expect(await screen.findByText("Gmail refused it.")).toBeInTheDocument();
  const read = engine.calls.filter((call) => call === "execution.list").length;
  await waitFor(() =>
    expect(engine.calls.filter((call) => call === "execution.list").length).toBeGreaterThan(read),
  );
  await shownCard("An intro to Nina is ready");
  expect(await screen.findByText(/Nina leads sales at Fabrikam/)).toBeInTheDocument();
});

it("a notice still opens a work's result on Approvals after its email went", async () => {
  const engine = new FakeEngine();
  finishedWith(
    engine,
    "intro-run",
    "An intro to Nina is ready",
    PRICING_DRAFT,
    { kind: "routine", id: "prospects" },
    { communication: "Nina leads sales at Fabrikam. The intro waits for your Send." },
  );
  engine.settleCard(PRICING_DRAFT.id, "sent");
  let openAlert: ((target: NotificationTarget) => void) | undefined;
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "mac",
        show: async () => true,
        onOpen: (callback) => {
          openAlert = callback;
          return () => undefined;
        },
      },
    },
  });
  openAlert?.({ session_id: "job-intro-run", execution_id: "intro-run", document_id: null });

  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  expect(await screen.findByText(/Nina leads sales at Fabrikam/)).toBeInTheDocument();
});

it("a review whose card is set aside still waits on Approvals", async () => {
  const engine = new FakeEngine();
  finishedWith(
    engine,
    "pricing",
    "Pricing follow-up",
    PRICING_DRAFT,
    { kind: "event", id: "pricing-change" },
    { disposition: { kind: "set_aside", until: Date.now() / 1000 + 3600 } },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  expect(await screen.findByRole("region", { name: PRICING_DRAFT.summary })).toBeVisible();
  expect(
    screen.getByText(/^Atlas is (stopped on|waiting on your yes for) 1 thing/),
  ).toBeInTheDocument();
  expect(rail().getByRole("button", { name: "Needs you, 1" })).toBeInTheDocument();
});
