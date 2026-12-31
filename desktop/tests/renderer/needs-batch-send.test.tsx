// A group's Send all from its card on Needs you: the card goes to its note at once, and what is
// sent when the note runs out is what the user saw, whole or not at all.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { press, setPressUndoMs, UNDO_MS, undoHeard } from "../../src/renderer/store/voice";
import { EMAIL, INVITE, NOW } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, undoRunsOut } from "./open-main-window";
import { engineDoes } from "./open-session";

const draft = (name: string, group: string, minutesOld: number): ApprovalCard => ({
  ...structuredClone(EMAIL),
  id: name,
  group,
  row_title: `Email to ${name}`,
  heading: `Email to ${name}`,
  summary: `Email to ${name}`,
  proposed_at: NOW - minutesOld * 60,
  content_revision: 1,
  body: {
    kind: "email.send",
    email: {
      to: [`${name}@acme.com`],
      cc: [],
      bcc: [],
      subject: "Hi",
      body: "Hi",
      thread_id: name,
    },
  },
});

/** An older invite, so the group opens first. */
const UNDER: ApprovalCard = { ...structuredClone(INVITE), proposed_at: NOW - 3_000 };

async function needsYou(cards: readonly ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, card);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  return { ...page, engine };
}

const asked = (engine: FakeEngine) =>
  engine.requests
    .filter((request) => request.method === "approval.decide_all")
    .map(({ params }) =>
      (params as { cards: { approval_id: string }[] }).cards.map((card) => card.approval_id).sort(),
    );
const statusOf = (engine: FakeEngine, id: string) => engine.cards.get(id)?.status;

afterEach(() => setPressUndoMs(0));

describe("while its Undo runs", () => {
  beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => void vi.useRealTimers());

  async function pressed() {
    const page = await needsYou([UNDER, draft("jordan", "sales", 1), draft("kai", "sales", 2)]);
    setPressUndoMs(UNDO_MS);
    const group = await screen.findByRole("region", { name: "2 emails to send" });
    await page.user.click(within(group).getByRole("button", { name: "Send all 2" }));
    expect(screen.queryByRole("region", { name: "2 emails to send" })).toBeNull();
    return page;
  }

  it("goes whole when nothing changed", async () => {
    const { engine } = await pressed();
    await undoRunsOut();
    expect(asked(engine)).toEqual([["jordan", "kai"]]);
  });

  it("sends nothing, and says so, once a draft's words changed", async () => {
    const { engine } = await pressed();
    const kai = { ...draft("kai", "sales", 2), content_revision: 2 };
    engine.cards.set("kai", kai);
    await engineDoes(() => engine.publish(kai.session_id, "approval.update", { card: kai }));
    await undoRunsOut();
    expect(asked(engine)).toEqual([]);
    expect(await screen.findByText(/One of them changed while this waited/)).toBeVisible();
  });

  it("sends nothing, and says so, once a draft was set aside", async () => {
    const { engine } = await pressed();
    const kai: ApprovalCard = { ...draft("kai", "sales", 2), status: "dismissed" };
    engine.cards.set("kai", kai);
    await engineDoes(() => engine.publish(kai.session_id, "approval.update", { card: kai }));
    await undoRunsOut();
    expect(await screen.findByText(/changed while this waited, so nothing was sent/)).toBeVisible();
    expect(asked(engine)).toEqual([]);
  });

  it("goes once though the user left the page, as a single send does", async () => {
    const { user, engine } = await pressed();
    await railTo(user, "Home");
    await undoRunsOut();
    await waitFor(() => expect(asked(engine)).toEqual([["jordan", "kai"]]));
    expect(screen.queryByText(/nothing was sent/i)).toBeNull();
  });

  it.each([
    ["both", ["jordan", "kai"], /They were already sent/],
    ["one", ["kai"], /Some of them were already sent, so this press sent nothing more/],
    ["one, perhaps,", ["kai"], /Some may have been sent: check them/, "unknown"],
  ] as const)("never says nothing was sent when another device sent %s", async (...row) => {
    const [, sent, words, status = "sent"] = row;
    const { engine } = await pressed();
    for (const id of sent) {
      const card = engine.cards.get(id);
      if (card) engine.cards.set(id, { ...card, status });
    }
    await undoRunsOut();
    expect(await screen.findByText(words)).toBeVisible();
    expect(asked(engine)).toEqual([]);
  });

  it("sends nothing once the user sends one of them on its own, though they undo that", async () => {
    const { engine } = await pressed();
    const kai = engine.cards.get("kai");
    act(() => press("kai", "approve", "Send", undefined, kai));
    expect(await screen.findByText(/sending one of them on its own/)).toBeVisible();
    act(() => undoHeard("kai"));
    await undoRunsOut();
    expect(asked(engine)).toEqual([]);
    expect(statusOf(engine, "kai")).toBe("pending");
  });

  it("says nothing was sent when the last look at the cards fails", async () => {
    const { engine } = await pressed();
    engine.handlers["approval.list"] = (_params, { refuse }) =>
      refuse({ code: -32000, message: "Atlas is restarting." });
    await undoRunsOut();
    expect(await screen.findByText("Atlas is restarting. Nothing was sent.")).toBeVisible();
    expect(asked(engine)).toEqual([]);
  });

  it("stops and says so when Atlas goes out of reach", async () => {
    const { engine } = await pressed();
    await engineDoes(() => engine.drop());
    expect(await screen.findByText(/out of reach, so nothing was sent/)).toBeVisible();
    await undoRunsOut();
    expect(asked(engine)).toEqual([]);
  });

  it("can't tell what went once the line drops with no answer, and says that", async () => {
    const { engine } = await pressed();
    engine.handlers["approval.decide_all"] = () => {};
    await undoRunsOut();
    await waitFor(() => expect(asked(engine)).toHaveLength(1));
    await engineDoes(() => engine.drop());
    expect(await screen.findByText(/Some may have been sent: check them/)).toBeVisible();
  });
});

it("says which of a group still waits, though its card has gone", async () => {
  const { user, engine } = await needsYou([
    draft("jordan", "sales", 1),
    draft("kai", "sales", 2),
    draft("lee", "sales", 3),
  ]);
  engine.handlers["approval.decide_all"] = ({ cards }, { answer }) => {
    const sent = cards.slice(0, 2).flatMap(({ approval_id }) => {
      const card = engine.cards.get(approval_id);
      return card ? [{ ...card, status: "sending" as const }] : [];
    });
    answer({ cards: sent, left: [{ approval_id: "lee", problem: "Its task was stopped." }] });
  };
  const group = await screen.findByRole("region", { name: "3 emails to send" });
  await user.click(within(group).getByRole("button", { name: "Send all 3" }));
  expect(
    await screen.findByText("1 of them is still waiting: Its task was stopped."),
  ).toBeVisible();
});
