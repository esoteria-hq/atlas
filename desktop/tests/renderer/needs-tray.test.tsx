// Needs you's tray under the hand: a card flicked up is said yes to and one pulled down is put
// off, by the same keys it has; anything less puts it back.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FOCUS_WAIT_MS } from "../../src/renderer/app/needs/NeedsList";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { atlasWork } from "./fake-atlas-work";
import { EMAIL, INVITE, NOW, openApprovals } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";

const SECOND: ApprovalCard = {
  ...EMAIL,
  id: "card-second",
  summary: "Email to ana@initech.com: Renewal",
  proposed_at: NOW - 1200,
};

afterEach(() => setPressUndoMs(0));

const tile = (card: ApprovalCard) => screen.getByRole("button", { name: rowOf(card.summary) });

/** Longer than this at rest before it is let go, and it wasn't thrown. */
const HELD_STILL_MS = 80;

/** Takes hold of `on`, pulls it `by` px down (up below zero), rests, and lets go. */
async function pull(on: Element, by: number, end: "up" | "escape" = "up") {
  act(() => {
    fireEvent.pointerDown(on, { button: 0, clientX: 300, clientY: 400, pointerType: "mouse" });
    for (const part of [0.1, 0.5, 1])
      fireEvent.pointerMove(window, { clientX: 300, clientY: 400 + by * part });
  });
  const said = document.querySelector<HTMLElement>(".need-slot");
  const armed = said?.dataset.armed !== undefined;
  const words = said?.querySelector(`[data-way="${said.dataset.toward ?? ""}"]`)?.textContent;
  await act(() => new Promise((done) => setTimeout(done, HELD_STILL_MS)));
  act(() => {
    if (end === "escape") fireEvent.keyDown(document.body, { key: "Escape" });
    fireEvent.pointerUp(window, { clientX: 300, clientY: 400 + by });
    fireEvent.click(on);
  });
  return { armed, words: words ?? null };
}

describe("a card on the tray in the hand", () => {
  it("flicked up, a tile goes as its own key sends it, and the open card stays open", async () => {
    const { engine } = await openApprovals();
    const open = await screen.findByRole("region", { name: INVITE.summary });

    expect(await pull(tile(EMAIL), -140)).toEqual({ armed: true, words: "Send" });

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "approve", by: "pressed" },
      ]),
    );
    expect(open).toBeInTheDocument();
  });

  it("pulled down, it is put off until the morning", async () => {
    const { engine } = await openApprovals();
    await screen.findByRole("region", { name: INVITE.summary });

    expect(await pull(tile(EMAIL), 140)).toEqual({ armed: true, words: "Not now" });

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "not_now" }]),
    );
  });

  it("let go too soon, or dropped by Escape, it goes back: nothing is decided or opened", async () => {
    const { engine } = await openApprovals();
    await screen.findByRole("region", { name: INVITE.summary });

    expect((await pull(tile(EMAIL), -40)).armed).toBe(false);
    expect((await pull(tile(EMAIL), -140, "escape")).armed).toBe(true);

    expect(engine.decisions).toEqual([]);
    expect(screen.getByRole("region", { name: INVITE.summary })).toBeInTheDocument();
    expect(tile(EMAIL).closest("li")).not.toHaveAttribute("data-away");
    expect(document.querySelector(".need-picture")).toBeNull();
  });

  it("the open card goes by its own keys too, and the next one opens", async () => {
    const { engine } = await openApprovals();
    const open = await screen.findByRole("region", { name: INVITE.summary });

    expect(await pull(open, -200)).toEqual({ armed: true, words: "Book" });

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: INVITE.id, decision: "approve" }]),
    );
    expect(await screen.findByRole("region", { name: EMAIL.summary })).toBeVisible();
  });

  it("a card that only a click approves can't be flicked, and a question has no yes to give", async () => {
    const engine = new FakeEngine();
    engine.cards.set(INVITE.id, structuredClone(INVITE));
    engine.cards.set(EMAIL.id, { ...structuredClone(EMAIL), click_only: true });
    atlasWork(
      engine,
      "prospects",
      { title: "Weekly prospects", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: "Which region?",
            options: ["Europe"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const row = await screen.findByRole("button", { name: rowOf(EMAIL.summary) });
    expect((await pull(row, -200)).armed).toBe(false);
    const question = await screen.findByRole("region", { name: "Which region?" });
    expect((await pull(question, -200)).armed).toBe(false);
    expect(engine.decisions).toEqual([]);
  });

  it("a send flicked away waits in the place it left, with its own Undo there", async () => {
    const { engine, user } = await openApprovals([INVITE, EMAIL, SECOND]);
    setPressUndoMs(5_000);
    await screen.findByRole("region", { name: INVITE.summary });

    await pull(tile(EMAIL), -140);
    await pull(tile(SECOND), -140);

    const bars = await screen.findAllByText(/^Sending in \d s$/);
    expect(bars).toHaveLength(2);
    const place = bars[0]?.closest("li") as HTMLElement;
    expect(place).toHaveAttribute("data-need-cell", `card:${EMAIL.id}`);
    expect(screen.queryByRole("button", { name: rowOf(EMAIL.summary) })).toBeNull();
    expect(screen.getByText(/^3 to approve/)).toBeInTheDocument();
    await user.click(within(place).getByRole("button", { name: "Undo" }));

    expect(place).toContainElement(tile(EMAIL));
    expect(screen.queryByRole("button", { name: rowOf(SECOND.summary) })).toBeNull();
    expect(engine.decisions).toEqual([]);
  });

  it("as an open card goes, the next in line opens and takes the keyboard", async () => {
    const { user } = await openApprovals([INVITE, EMAIL, SECOND]);
    await screen.findByRole("region", { name: INVITE.summary });
    await user.keyboard("{ArrowRight}");
    const email = await screen.findByRole("region", { name: EMAIL.summary });

    await user.click(within(email).getByRole("button", { name: "Send" }));

    const next = await screen.findByRole("region", { name: SECOND.summary });
    await waitFor(() => expect(next).toHaveFocus());
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    // What is said now lands on the card that is open.
    expect(next.closest(".dotlight")).not.toBeNull();
  });

  it("an Undo in the place a tile left gives the keyboard to that tile", async () => {
    const { user } = await openApprovals([INVITE, EMAIL, SECOND]);
    setPressUndoMs(5_000);
    const open = await screen.findByRole("region", { name: INVITE.summary });
    act(() => open.focus());
    await user.keyboard("{Escape}");
    await waitFor(() => expect(tile(INVITE)).toHaveFocus());
    await act(() => new Promise((done) => setTimeout(done, FOCUS_WAIT_MS)));
    await pull(tile(SECOND), -140);

    await user.click(await screen.findByRole("button", { name: "Undo" }));

    await waitFor(() => expect(tile(SECOND)).toHaveFocus());
  });

  it("the open card's Undo, in its note, opens it again with the keyboard on it", async () => {
    const { engine, user } = await openApprovals([EMAIL, SECOND]);
    setPressUndoMs(5_000);
    const card = await screen.findByRole("region", { name: EMAIL.summary });
    await user.click(within(card).getByRole("button", { name: "Send" }));

    await user.click(await screen.findByRole("button", { name: /^Undo: / }));

    const again = await screen.findByRole("region", { name: EMAIL.summary });
    await waitFor(() => expect(again).toHaveFocus());
    expect(engine.decisions).toEqual([]);
  });

  it("a card a click alone approves, and a sign-in, can still be put off by a pull down", async () => {
    const { engine } = await openApprovals([INVITE, { ...EMAIL, click_only: true }]);
    await screen.findByRole("region", { name: INVITE.summary });

    expect(await pull(tile(EMAIL), 140)).toEqual({ armed: true, words: "Not now" });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "not_now" }]),
    );
  });
});

describe("the open question", () => {
  const QUESTION = "Which region?";
  async function openQuestion() {
    const engine = new FakeEngine();
    engine.cards.set(EMAIL.id, structuredClone(EMAIL));
    atlasWork(
      engine,
      "prospects",
      { title: "Weekly prospects", needs_you: true },
      { status: "waiting", wait_reason: "answer", updated_at: 1 },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: QUESTION,
            options: ["Europe", "Asia"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: QUESTION });
    await within(card).findByRole("button", { name: "Europe" });
    return { ...page, engine, card };
  }

  it("once Atlas has the answer it goes, and the next card opens", async () => {
    const { engine, user, card } = await openQuestion();
    engine.handlers["task.answer"] = ({ task_id }, { answer }) => {
      const task = engine.tasks.get(task_id);
      if (task) engine.tasks.set(task_id, { ...task, status: "running", wait_reason: null });
      answer({ accepted: true });
    };

    await user.click(within(card).getByRole("button", { name: "Europe" }));

    const next = await screen.findByRole("region", { name: EMAIL.summary });
    expect(document.querySelector("[data-need-cell^='work:']")).toBeNull();
    await waitFor(() => expect(next).toHaveFocus());
  });

  it("an answer Atlas couldn't take stays on its card, which says so", async () => {
    const { engine, user, card } = await openQuestion();
    engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: false });

    await user.click(within(card).getByRole("button", { name: "Europe" }));

    const kept = await screen.findByRole("region", { name: QUESTION });
    expect(await within(kept).findByRole("alert")).toHaveTextContent(/^That question changed/);
    expect(within(kept).getByRole("button", { name: "Europe" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(kept).getByRole("button", { name: "Try again" })).toBeEnabled();
  });

  it("work whose question has just changed says so in its place, never an empty card", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "prospects",
      { title: "Weekly prospects", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    // The task has gone on, and the list of what needs the user hasn't heard yet.
    const list = engine.handlers["task.list"];
    engine.handlers["task.list"] = (params, exchange) =>
      list(params, {
        ...exchange,
        answer: ({ tasks, ...rest }) =>
          exchange.answer({
            ...rest,
            tasks: tasks.map((task) => ({ ...task, status: "ready" as const, wait_reason: null })),
          }),
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const card = await screen.findByRole("region", { name: "Weekly prospects" });
    expect(await within(card).findByText("This changed a moment ago.")).toBeVisible();
    expect(within(card).getByRole("button", { name: "Look again" })).toBeEnabled();
  });
});
