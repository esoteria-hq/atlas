// Canonical approval-list invalidation refreshes peers without replacing newer action state.
import { afterEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { createApprovals } from "../../src/renderer/store/approvals";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";

const cleanups: (() => void)[] = [];
afterEach(() => {
  for (const cleanup of cleanups.splice(0)) cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function open(fake: FakeEngine) {
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", fake.WebSocket);
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  await vi.advanceTimersByTimeAsync(0);
  const approvals = createApprovals(client);
  const stop = approvals.$approvals.listen(() => undefined);
  cleanups.push(() => {
    stop();
    client.close();
  });
  await vi.advanceTimersByTimeAsync(0);
  return approvals;
}

it("refreshes all 260 canonical peer rows from one approval invalidation", async () => {
  const fake = new FakeEngine();
  const cards = Array.from({ length: 260 }, (_, index): ApprovalCard => ({
    ...structuredClone(PRICING_DRAFT),
    id: `card-${index}`,
    session_id: `work-${index}`,
    row_title: `Original ${index}`,
    state_revision: 1,
  }));
  for (const card of cards) fake.cards.set(card.id, card);
  const approvals = await open(fake);
  expect(approvals.$approvals.get().parts).toHaveLength(260);
  for (const [index, card] of cards.entries())
    fake.cards.set(card.id, { ...card, row_title: `Current ${index}` });

  fake.pages.changed(["approvals"]);
  await vi.advanceTimersByTimeAsync(0);

  expect(
    approvals.$approvals
      .get()
      .parts.map(({ card }) => card.row_title)
      .sort(),
  ).toEqual(cards.map((_, index) => `Current ${index}`).sort());
});

it("rereads after an invalidation during a stale read and then replaces same-revision row words", async () => {
  const fake = new FakeEngine();
  const card: ApprovalCard = {
    ...structuredClone(PRICING_DRAFT),
    state_revision: 1,
    row_title: "Before",
  };
  let answerStale = () => {};
  let reads = 0;
  fake.handlers["approval.list"] = (_params, { answer }) => {
    reads += 1;
    if (reads === 1) answerStale = () => answer({ cards: [card] });
    else answer({ cards: [{ ...card, row_title: "Current" }] });
  };
  const approvals = await open(fake);
  expect(reads).toBe(1);
  fake.publish(card.session_id, "approval.update", {
    card: { ...card, row_title: "Earlier event" },
  });
  await vi.advanceTimersByTimeAsync(0);
  for (let index = 0; index < 40; index += 1) fake.pages.changed(["approvals"]);
  await vi.advanceTimersByTimeAsync(0);
  answerStale();
  await vi.advanceTimersByTimeAsync(0);

  expect(reads).toBe(2);
  expect(
    approvals.$approvals.get().parts.find((part) => part.card.id === card.id)?.card.row_title,
  ).toBe("Current");
});

it("keeps newer action state when the invalidated list still has an older revision", async () => {
  const fake = new FakeEngine();
  const card: ApprovalCard = { ...structuredClone(PRICING_DRAFT), state_revision: 1 };
  fake.cards.set(card.id, card);
  const approvals = await open(fake);
  fake.publish(card.session_id, "approval.update", {
    card: { ...card, state_revision: 2, status: "sent", lifecycle: { status: "sent" } },
  });
  fake.pages.changed(["approvals"]);
  await vi.advanceTimersByTimeAsync(0);

  expect(
    approvals.$approvals.get().parts.find((part) => part.card.id === card.id)?.card,
  ).toMatchObject({
    status: "sent",
    state_revision: 2,
  });
});

it("keeps a primary retry overlay through invalidation until a newer action state arrives", async () => {
  const fake = new FakeEngine();
  const card: ApprovalCard = {
    ...structuredClone(PRICING_DRAFT),
    state_revision: 2,
    status: "sending",
    lifecycle: { status: "sending" },
  };
  fake.cards.set(card.id, card);
  const approvals = await open(fake);
  fake.publish(card.session_id, "approval.update", {
    card: {
      ...card,
      lifecycle: { status: "sending", rate_limited: { provider: "Slack", retry_at: 500 } },
    },
  });
  await vi.advanceTimersByTimeAsync(0);
  fake.pages.changed(["approvals"]);
  approvals.refresh();
  await vi.advanceTimersByTimeAsync(0);

  expect(
    approvals.$approvals.get().parts.find((part) => part.card.id === card.id)?.card,
  ).toMatchObject({
    lifecycle: { status: "sending", rate_limited: { provider: "Slack", retry_at: 500 } },
    outcome: { state: "working", why: "Slack is rate limiting." },
  });
  const sentCard: ApprovalCard = {
    ...card,
    state_revision: 3,
    status: "sent",
    lifecycle: { status: "sent" },
  };
  fake.cards.set(card.id, sentCard);
  fake.publish(card.session_id, "approval.update", { card: sentCard });
  fake.pages.changed(["approvals"]);
  await vi.advanceTimersByTimeAsync(0);

  expect(
    approvals.$approvals.get().parts.find((part) => part.card.id === card.id)?.card,
  ).toMatchObject({
    state_revision: 3,
    status: "sent",
    lifecycle: { status: "sent" },
  });
});
