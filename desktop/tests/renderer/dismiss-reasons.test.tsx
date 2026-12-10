// After Dismiss on a card of Atlas's own work, its place asks why for a few seconds, one tap each.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ApprovalCard, ExecutionCard, NotificationTarget } from "../../src/contract/generated";
import {
  $whyDismissed,
  askWhy,
  endWhy,
  REASONS_MS,
  THANKS_MS,
  whyGiven,
} from "../../src/renderer/store/dismiss-reasons";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { FOLLOW_UPS } from "./fake-follow-ups";
import { actOf, openCard, openMainWindow, railTo, shownCard } from "./open-main-window";

const REASONS = ["Not useful", "Already handled", "Wrong time", "Stop bringing these"];
const asking = (heading: string) =>
  screen.queryByRole("group", { name: `Why did you dismiss “${heading}”?` });

afterEach(() => {
  vi.useRealTimers();
  act(() => endWhy());
});

function ownFinding(engine: FakeEngine) {
  atlasWork(engine, "globex", {
    title: "Globex renewed for another year",
    communication: "Nothing new was asked; the renewal stands as it was.",
    own_work: true,
  });
}

const sentReasons = (engine: FakeEngine) =>
  engine.requestKeys.sent.filter(({ method }) => method === "trail.dismiss_reason");

it("a Finding of Atlas's own work asks why in its place on Home, and keeps the reason pressed", async () => {
  const engine = new FakeEngine();
  ownFinding(engine);
  const { user } = await openMainWindow({ engine });
  const body = within(await shownCard("Globex renewed for another year"));

  await user.click(body.getByRole("button", { name: "Dismiss" }));

  const why = within(
    await screen.findByRole("group", {
      name: "Why did you dismiss “Globex renewed for another year”?",
    }),
  );
  expect(why.getAllByRole("button").map((key) => key.textContent)).toEqual(REASONS);
  expect(
    screen.getByRole("button", { name: actOf("Globex renewed for another year") }),
  ).toBeVisible();
  await user.click(why.getByRole("button", { name: "Not useful" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual([
      { card: "atlas", id: "globex", reason: "not_useful" },
    ]),
  );
  expect(sentReasons(engine)).toHaveLength(1);
  expect(await screen.findByText("Thanks. Atlas will weigh that.")).toBeVisible();
});

it("Stop bringing these as the reason keeps the rule in the user's name", async () => {
  const engine = new FakeEngine();
  ownFinding(engine);
  const { user } = await openMainWindow({ engine });
  const body = within(await shownCard("Globex renewed for another year"));

  await user.click(body.getByRole("button", { name: "Dismiss" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Stop bringing these" }));

  await waitFor(() =>
    expect(engine.attention.rules).toEqual([
      'Stop bringing me cards like "Globex renewed for another year".',
    ]),
  );
  expect(await screen.findByText("Got it. Atlas won't bring cards like this.")).toBeVisible();
});

it("Dismiss with no reason pressed: the reasons go after their seconds and nothing is sent", async () => {
  const engine = new FakeEngine();
  ownFinding(engine);
  await openMainWindow({ engine });
  const body = within(await shownCard("Globex renewed for another year"));

  // user-event hangs under fake timers; the press is a plain click (tests/typing-fakes-the-date).
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  fireEvent.click(body.getByRole("button", { name: "Dismiss" }));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(asking("Globex renewed for another year")).not.toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(REASONS_MS));

  expect(asking("Globex renewed for another year")).toBeNull();
  expect(engine.attention.dismissed.map((card) => card.id)).toEqual(["globex"]);
  expect(sentReasons(engine)).toEqual([]);
});

it("a Finding of a routine the user made dismisses as before, asking nothing", async () => {
  const engine = new FakeEngine();
  routineRun(engine, "monday-run", "Weekly prospects", {
    title: "Three deals went quiet",
    communication: "Contoso, Litware and Wingtip haven't replied in two weeks.",
  });
  const { user } = await openMainWindow({ engine });
  const body = within(await shownCard("Three deals went quiet"));

  await user.click(body.getByRole("button", { name: "Dismiss" }));

  await waitFor(() =>
    expect(engine.attention.dismissed.map((card) => card.id)).toEqual(["monday-run"]),
  );
  expect(asking("Three deals went quiet")).toBeNull();
});

it("a draft Atlas's own work proposed asks why in its place on Needs you after Discard", async () => {
  const engine = new FakeEngine();
  const draft: ApprovalCard = {
    ...structuredClone(PRICING_DRAFT),
    execution_id: "pricing",
    own_work: true,
  };
  engine.waiting(draft);
  atlasWork(engine, "pricing", {
    title: "Pricing follow-up",
    communication: "The pricing follow-up waits for your yes.",
    reviews: [draft],
    own_work: true,
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await openCard(user, PRICING_DRAFT.summary));

  await user.click(card.getByRole("button", { name: "Discard" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Already handled" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual([
      { card: "approval", id: draft.id, reason: "already_handled" },
    ]),
  );
});

const headingCounts = (within: ParentNode = document) =>
  [...within.querySelectorAll("[data-label-count]")].map((count) =>
    count.textContent?.replace("·", "").trim(),
  );

it("while a Finding's reasons show on Home, no heading counts it or reads 0 over it", async () => {
  const engine = new FakeEngine();
  ownFinding(engine);
  const { user } = await openMainWindow({ engine });
  const body = within(await shownCard("Globex renewed for another year"));

  await user.click(body.getByRole("button", { name: "Dismiss" }));
  await screen.findByRole("group", { name: /^Why did you dismiss/ });

  expect(headingCounts()).not.toContain("0");
  expect(headingCounts()).not.toContain("1");
});

it("while a draft's reasons show on Needs you, its group heading neither counts it nor reads 0", async () => {
  const engine = new FakeEngine();
  ownDrafts(engine, "pricing", [PRICING_DRAFT]);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await openCard(user, PRICING_DRAFT.summary));

  await user.click(card.getByRole("button", { name: "Discard" }));
  await screen.findByRole("group", { name: /^Why did you dismiss/ });

  expect(headingCounts(screen.getByRole("region", { name: "Today" }))).toEqual([]);
});

it("keeps optional feedback without a stopped heading after the last blocker is discarded", async () => {
  const engine = new FakeEngine();
  const draft = { ...PRICING_DRAFT, execution_id: "pricing", own_work: true };
  engine.waiting(draft);
  atlasWork(
    engine,
    "pricing",
    { title: "Pricing follow-up", reviews: [draft], own_work: true },
    { status: "waiting", wait_reason: "approval" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const now = within(screen.getByRole("region", { name: "Now" }));
  expect(now.getByRole("heading", { level: 2 })).toHaveAccessibleName(
    /^Now\s*Atlas is stopped\s*1$/,
  );
  const card = within(await openCard(user, draft.summary));

  await user.click(card.getByRole("button", { name: "Discard" }));

  expect(await now.findByRole("group", { name: /^Why did you dismiss/ })).toBeVisible();
  expect(now.getByRole("heading", { level: 2 })).toHaveAccessibleName("Now");
});

function ownDrafts(engine: FakeEngine, work: string, cards: ApprovalCard[]): ApprovalCard[] {
  const own = cards.map((card) => ({
    ...structuredClone(card),
    execution_id: work,
    own_work: true,
  }));
  for (const card of own) engine.cards.set(card.id, card);
  atlasWork(engine, work, {
    title: "Follow-ups after the webinar",
    communication: "The follow-ups wait for your Send.",
    reviews: own,
    own_work: true,
  });
  return own;
}

it("a card group of Atlas's own work asks why after Dismiss all, and keeps the reason for each card", async () => {
  const engine = new FakeEngine();
  ownDrafts(engine, "webinar", FOLLOW_UPS);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const group = await screen.findByRole("region", { name: "3 emails to send" });

  await user.click(within(group).getByRole("button", { name: "Dismiss all" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Not useful" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual(
      FOLLOW_UPS.map((card) => ({ card: "approval", id: card.id, reason: "not_useful" })),
    ),
  );
  expect(sentReasons(engine)).toHaveLength(1);
});

it("one card of a group of Atlas's own work asks why on its own Dismiss, and the rest stay", async () => {
  const engine = new FakeEngine();
  const [priya] = ownDrafts(engine, "webinar", FOLLOW_UPS);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const group = within(await screen.findByRole("region", { name: "3 emails to send" }));
  await user.click(group.getByRole("button", { name: /Email to priya@acme.com/ }));
  const letter = within(
    await screen.findByRole("region", priya !== undefined ? { name: priya.summary } : undefined),
  );

  await user.click(letter.getByRole("button", { name: "Discard" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Wrong time" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual([
      { card: "approval", id: priya?.id, reason: "wrong_time" },
    ]),
  );
  expect(screen.getByLabelText(/^2 emails to send/)).toBeVisible();
});

it("a stuck card of Atlas's own work asks why after its Dismiss", async () => {
  const engine = new FakeEngine();
  const [stuck] = ownDrafts(engine, "pricing", [
    {
      ...PRICING_DRAFT,
      status: "failed",
      lifecycle: { status: "failed", stuck: true, problem: "Gmail said the address bounced." },
    },
  ]);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await openCard(user, PRICING_DRAFT.summary));

  await user.click(card.getByRole("button", { name: "Discard" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Wrong time" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual([
      { card: "approval", id: stuck?.id, reason: "wrong_time" },
    ]),
  );
});

it("a Finding of Atlas's own work opened from its notice asks why after its Dismiss", async () => {
  const engine = new FakeEngine();
  ownFinding(engine);
  let openAlert: ((target: NotificationTarget) => void) | undefined;
  const { user } = await openMainWindow({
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
  act(() => openAlert?.({ session_id: "job-globex", execution_id: "globex", document_id: null }));
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  const finding = within(
    await screen.findByRole("region", { name: "Globex renewed for another year" }),
  );

  await user.click(finding.getByRole("button", { name: "Dismiss" }));
  const why = await screen.findByRole("group", { name: /^Why did you dismiss/ });
  await user.click(within(why).getByRole("button", { name: "Already handled" }));

  await waitFor(() =>
    expect(engine.attention.reasons).toEqual([
      { card: "atlas", id: "globex", reason: "already_handled" },
    ]),
  );
});

it("a late answer for one card neither thanks nor closes the row asking about the next", () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  const place = (id: string) => ({ list: "found" as const, work: { id } as ExecutionCard });
  askWhy({ card: "atlas", ids: ["acme"], heading: "Acme went quiet", place: place("acme") });
  askWhy({ card: "atlas", ids: ["globex"], heading: "Globex renewed", place: place("globex") });

  whyGiven({ card: "atlas", ids: ["acme"] }, "not_useful");
  vi.advanceTimersByTime(THANKS_MS);

  expect($whyDismissed.get()).toMatchObject({ ids: ["globex"], given: null });
});
