// Needs you's batch send: one press is one card group, named by who it reaches, and what goes is
// what the user saw, whole or not at all.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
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

/** An invite that opens at the top, so the drafts under it are rows. */
const ON_TOP: ApprovalCard = { ...structuredClone(INVITE), proposed_at: NOW };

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
const sendKey = () => screen.findByRole("button", { name: /^Send \d+ drafts/ });

afterEach(() => setPressUndoMs(0));

describe("a batch send with drafts from two pieces of work", () => {
  it.each([
    ["the lone draft newest", 1],
    ["the lone draft oldest", 9],
  ])("sends one group, whichever comes first: %s", async (_, age) => {
    const { user, engine } = await needsYou([
      ON_TOP,
      draft("jordan", "sales", 3),
      draft("kai", "sales", 4),
      draft("inez", "operations", age),
    ]);
    const key = await sendKey();
    expect(key.textContent).toMatch(/^Send 2 drafts to (Jordan and Kai|Kai and Jordan)$/);

    await user.click(key);
    await waitFor(() => expect(asked(engine)).toEqual([["jordan", "kai"]]));
    await waitFor(() => expect(statusOf(engine, "kai")).toBe("sending"));
    expect(statusOf(engine, "jordan")).toBe("sending");
    expect(statusOf(engine, "inez")).toBe("pending");
  });

  it("tells apart two people of one name, and reads a written name and a Slack DM as people", async () => {
    const [jordan, other] = [draft("jordan", "sales", 3), draft("kai", "sales", 4)];
    if (other.body.kind === "email.send") other.body.email.to = ["jordan@globex.com"];
    const { engine } = await needsYou([ON_TOP, jordan, other]);
    expect((await sendKey()).textContent).toBe(
      "Send 2 drafts to jordan@acme.com and jordan@globex.com",
    );
    const written = { ...draft("kai", "sales", 4), content_revision: 2 };
    if (written.body.kind === "email.send")
      written.body.email.to = ['"Kai Lund" <Kai.L@acme.com>', "JORDAN@acme.com"];
    engine.cards.set("kai", written);
    await engineDoes(() =>
      engine.publish(written.session_id, "approval.update", { card: written }),
    );
    expect(
      await screen.findByRole("button", { name: "Send 2 drafts to Jordan and Kai Lund" }),
    ).toBeVisible();
  });

  it("offers no batch when each draft is its own decision", async () => {
    await needsYou([draft("jordan", "sales", 3), draft("inez", "operations", 1)]);
    await screen.findByRole("region", { name: "Email to inez" });
    expect(screen.queryByRole("button", { name: /^Send \d+ drafts/ })).toBeNull();
  });

  it("counts everyone it reaches, copies included", async () => {
    const [jordan, kai] = [draft("jordan", "sales", 3), draft("kai", "sales", 4)];
    if (kai.body.kind === "email.send") kai.body.email.cc = ["lee@acme.com", "noor@acme.com"];
    await needsYou([ON_TOP, jordan, kai]);
    expect((await sendKey()).textContent).toBe("Send 2 drafts to Jordan, Kai and 2 more");
  });
});

describe("while its Undo runs", () => {
  beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => void vi.useRealTimers());

  async function pressed() {
    const page = await needsYou([ON_TOP, draft("jordan", "sales", 3), draft("kai", "sales", 4)]);
    setPressUndoMs(UNDO_MS);
    await page.user.click(await sendKey());
    return page;
  }

  const openGroup = async (user: Awaited<ReturnType<typeof pressed>>["user"]) => {
    await user.click(screen.getByRole("button", { name: /^2 emails to send/ }));
    return screen.findByRole("region", { name: "2 emails to send" });
  };

  it("goes whole when nothing changed", async () => {
    const { engine } = await pressed();
    await undoRunsOut();
    expect(asked(engine)).toEqual([["jordan", "kai"]]);
  });

  it("sends nothing, and says so, once a draft's words changed", async () => {
    const { engine } = await pressed();
    const kai = { ...draft("kai", "sales", 4), content_revision: 2 };
    engine.cards.set("kai", kai);
    await engineDoes(() => engine.publish(kai.session_id, "approval.update", { card: kai }));
    await undoRunsOut();
    expect(asked(engine)).toEqual([]);
    expect(await screen.findByText(/One of them changed while this waited/)).toBeVisible();
  });

  it("sends nothing, and says so, once a draft was set aside", async () => {
    const { user, engine } = await pressed();
    const group = await openGroup(user);
    await user.click(within(group).getByRole("button", { name: /Email to kai/ }));
    await user.click(within(group).getByRole("button", { name: "Not now" }));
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

  it("is one press wherever it is offered: the card shows the toolbar's countdown and undoes it", async () => {
    const { user, engine } = await pressed();
    const group = await openGroup(user);
    expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
    expect(within(group).queryByRole("button", { name: "Send all 2" })).toBeNull();
    await user.click(within(group).getByRole("button", { name: "Undo" }));
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    await undoRunsOut();
    expect(asked(engine)).toEqual([]);

    await user.click(within(group).getByRole("button", { name: "Send all 2" }));
    await undoRunsOut();
    await waitFor(() => expect(asked(engine)).toEqual([["jordan", "kai"]]));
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
    const { user, engine } = await pressed();
    const group = await openGroup(user);
    await user.click(within(group).getByRole("button", { name: /Email to kai/ }));
    await user.click(within(group).getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/sending one of them on its own/)).toBeVisible();
    await user.click(within(group).getByRole("button", { name: "Undo" }));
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
