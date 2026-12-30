// Going through Needs you: each thing settled goes at once, a note holds the way back, and the next
// one opens at the top left; the drafts sent together are seen first and decided one by one.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { SAME_SENTENCE_MS } from "../../src/renderer/app/cards/use-asking";
import { arrange } from "../../src/renderer/app/needs/tray-rows";
import { PRESS_ROOM } from "../../src/renderer/components/ui/press-room";
import { runUndo } from "../../src/renderer/store/undo";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
import { EMAIL, INVITE, NOW, openApprovals } from "./approvals-world";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { FOLLOW_UPS, openNeeds } from "./fake-follow-ups";
import { did, minutesAgo } from "./home-today-world";
import { openMainWindow, railTo, rowOf, undoRunsOut } from "./open-main-window";

const SECOND: ApprovalCard = {
  ...EMAIL,
  id: "card-second",
  session_id: "session-8",
  summary: "Email to ana@initech.com: Renewal",
  body: {
    kind: "email.send",
    email: {
      to: ["ana@initech.com"],
      cc: ["lee@initech.com"],
      bcc: [],
      subject: "Renewal",
      body: "Hi Ana,\n\nHere it is.",
      thread_id: "t-renewal",
    },
  },
  proposed_at: NOW - 1200,
};

const QUESTION = "Which region?";
/** A question stopping Atlas, work that is stuck, and two drafts. */
async function openQueue() {
  const engine = new FakeEngine();
  for (const card of [EMAIL, SECOND]) engine.cards.set(card.id, structuredClone(card));
  atlasWork(
    engine,
    "prospects",
    { title: "Weekly prospects", needs_you: true, scheduled_at: NOW + 60 },
    { status: "waiting", wait_reason: "answer", updated_at: 1 },
  );
  atlasWork(engine, "linear", {
    title: "Atlas stopped watching Linear",
    stuck: { fix: "try_again", reason: "Linear timed out." },
    needs_you: true,
    scheduled_at: NOW,
  });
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

const answersTo = (engine: FakeEngine) =>
  engine.requests.filter((one) => one.method === "task.answer").map((one) => one.params);
const attention = (engine: FakeEngine) =>
  engine.requests.filter((one) => one.method === "execution.attention").map((one) => one.params);
const undoKey = () => screen.getByRole("button", { name: /^Undo: / });
const region = (name: string) => screen.findByRole("region", { name });
const gone = (name: string) => expect(screen.queryByRole("region", { name })).toBeNull();
/** The thing laid first in the group the open card stands in, and its row. */
const leads = () => {
  const [cell, ...more] = document.querySelectorAll<HTMLElement>("[data-need-cell][data-leads]");
  expect(more).toEqual([]);
  return cell?.querySelector("[data-need] section")?.getAttribute("aria-label");
};

afterEach(() => {
  vi.useRealTimers();
  setPressUndoMs(0);
});

describe("a yes or an answer", () => {
  it("opens the next card at once; the answer goes only when its note has", async () => {
    const { engine, user, card } = await openQueue();
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });

    await user.click(within(card).getByRole("button", { name: "Europe" }));

    gone(QUESTION);
    const next = await region("Atlas stopped watching Linear");
    expect(leads()).toBe("Atlas stopped watching Linear");
    await waitFor(() => expect(next).toHaveFocus());
    expect(undoKey()).toHaveAccessibleName("Undo: Telling Atlas “Europe”");
    await act(() => vi.advanceTimersByTimeAsync(UNDO_MS - 1_000));
    expect(answersTo(engine)).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    await waitFor(() =>
      expect(answersTo(engine)).toEqual([
        { task_id: "prospects", question_id: "q-1", text: "Europe" },
      ]),
    );
    expect(screen.queryByRole("button", { name: /^Undo: / })).toBeNull();
  });

  it.each(["its key", "the Edit menu"])("taken back by %s, nothing goes", async (by) => {
    const { engine, user, card } = await openQueue();
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(card).getByRole("button", { name: "Europe" }));

    if (by === "its key") {
      await user.click(undoKey());
      const again = await region(QUESTION);
      expect(within(again).getByRole("button", { name: "Europe" })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
    } else {
      await act(() => runUndo().then(() => undefined));
      expect(await screen.findByRole("button", { name: rowOf(QUESTION) })).toBeVisible();
    }

    expect(screen.queryByRole("button", { name: /^Undo: / })).toBeNull();
    await undoRunsOut();
    expect(answersTo(engine)).toEqual([]);
  });

  it("answered by a letter it goes a moment later, so a sentence that begins with it is kept", async () => {
    const { engine, user, card } = await openQueue();
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    act(() => card.focus());

    await user.keyboard("Ask Sam");
    await act(() => vi.advanceTimersByTimeAsync(SAME_SENTENCE_MS + 1));
    expect(within(card).getByRole("textbox", { name: "Your answer" })).toHaveValue("Ask Sam");
    await user.clear(within(card).getByRole("textbox", { name: "Your answer" }));

    act(() => card.focus());
    await user.keyboard("b");
    expect(card).toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(SAME_SENTENCE_MS + 1));
    gone(QUESTION);
    expect(undoKey()).toHaveAccessibleName("Undo: Telling Atlas “Asia”");
    await undoRunsOut();
    expect(answersTo(engine)).toMatchObject([{ text: "Asia" }]);
  });

  it("an answer Atlas couldn't take is said, and its question waits again", async () => {
    const { engine, user, card } = await openQueue();
    engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: false });
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(card).getByRole("button", { name: "Europe" }));
    await undoRunsOut();

    expect(await screen.findByText(/^That question changed/)).toBeVisible();
    await user.click(await screen.findByRole("button", { name: rowOf(QUESTION) }));
    const again = await region(QUESTION);
    expect(within(again).getByRole("button", { name: "Try again" })).toBeEnabled();
  });

  it("a Send goes at once too, is still sent after the page is left, and no sooner", async () => {
    const { engine, user } = await openApprovals([EMAIL, SECOND]);
    const email = await region(EMAIL.summary);
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });

    await user.click(within(email).getByRole("button", { name: "Send" }));

    gone(EMAIL.summary);
    expect(await region(SECOND.summary)).toBeVisible();
    await railTo(user, "Settings");
    await act(() => vi.advanceTimersByTimeAsync(UNDO_MS - 1_000));
    expect(engine.decisions).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(engine.decisions).toMatchObject([
      { approval_id: EMAIL.id, decision: "approve", by: "pressed" },
    ]);
  });

  it("a Send Atlas refuses is named, and its card waits again with why", async () => {
    const { engine, user } = await openApprovals([EMAIL, SECOND]);
    const email = await region(EMAIL.summary);
    engine.handlers["approval.decide"] = (_params, { refuse }) =>
      refuse({ code: -32602, message: "This draft changed." });
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(email).getByRole("button", { name: "Send" }));
    await undoRunsOut();

    expect(
      await screen.findByText(/^“Re: Pricing for Q4” is still waiting\. .*This draft changed\./),
    ).toBeVisible();
    await user.click(await screen.findByRole("button", { name: rowOf(EMAIL.summary) }));
    expect(await region(EMAIL.summary)).toHaveTextContent("This draft changed.");
  });

  it("a group in its note goes on when the page is left, and is sent once", async () => {
    const { engine, user } = await openNeeds([...FOLLOW_UPS, INVITE]);
    const group = await region("3 emails to send");
    setPressUndoMs(UNDO_MS);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(group).getByRole("button", { name: "Send all 3" }));
    gone("3 emails to send");

    await railTo(user, "Settings");
    const sent = () => engine.requests.filter((one) => one.method === "approval.decide_all");
    expect(sent()).toHaveLength(0);
    await undoRunsOut();
    expect(sent()).toHaveLength(1);

    await railTo(user, /^Needs you/);
    gone("3 emails to send");
  });
});

describe("Stop this task", () => {
  it("goes at once, is held while its note stands, and Undo asks nothing of Atlas", async () => {
    const { engine, user, card } = await openQueue();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(card).getByRole("button", { name: "Stop this task" }));

    gone(QUESTION);
    expect(await region("Atlas stopped watching Linear")).toBeVisible();
    expect(undoKey()).toHaveAccessibleName("Undo: Stopping “Weekly prospects”");
    await user.click(undoKey());
    // Back as it was stopped: open, with the focus in it.
    const back = await region(QUESTION);
    await waitFor(() => expect(back).toHaveFocus());
    await undoRunsOut();
    expect(attention(engine)).toEqual([]);
  });

  it("left alone, it stops the task once the note has gone", async () => {
    const { engine, user, card } = await openQueue();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(card).getByRole("button", { name: "Stop this task" }));
    await undoRunsOut();

    expect(attention(engine)).toEqual([
      {
        task_id: "prospects",
        action: "dismiss",
        question_id: "q-1",
        question_task_id: "prospects",
      },
    ]);
    expect(screen.queryByRole("button", { name: rowOf(QUESTION) })).toBeNull();
  });

  it("one Atlas couldn't stop is said, and comes back", async () => {
    const { engine, user, card } = await openQueue();
    engine.handlers["execution.attention"] = (_params, { answer }) => answer({ accepted: false });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(within(card).getByRole("button", { name: "Stop this task" }));
    await undoRunsOut();

    expect(await screen.findByText(/^Atlas couldn't take this card off/)).toBeVisible();
    expect(await screen.findByRole("button", { name: rowOf(QUESTION) })).toBeVisible();
  });
});

it("“Show me the next one” goes round everything, what stops Atlas first, and back to the start", async () => {
  const { user } = await openQueue();
  const next = () => user.click(screen.getByRole("button", { name: "Show me the next one" }));
  for (const name of [
    "Atlas stopped watching Linear",
    EMAIL.summary,
    SECOND.summary,
    QUESTION,
    "Atlas stopped watching Linear",
  ]) {
    await next();
    expect(await region(name)).toBeVisible();
    // Wherever it stood, it is the one laid first in its group.
    expect(leads()).toBe(name);
  }
});

describe("Send together", () => {
  async function openWindow() {
    const page = await openApprovals([EMAIL, SECOND, INVITE]);
    await page.user.click(await screen.findByRole("button", { name: "Send 2 emails" }));
    const shown = within(screen.getByRole("dialog"));
    return { ...page, shown };
  }

  it("lists who each reaches and what it is about, and sends nothing by opening", async () => {
    const { engine, user, shown } = await openWindow();
    expect(shown.getAllByRole("listitem").map((one) => one.textContent)).toEqual([
      expect.stringContaining("sam@globex.comRe: Pricing for Q4"),
      expect.stringContaining("ana@initech.com, lee@initech.comRenewal"),
    ]);
    await user.click(shown.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(engine.decisions).toEqual([]);
  });

  it("leaves out what the user unticks, and its key says how many go", async () => {
    const { engine, user, shown } = await openWindow();
    await user.click(shown.getByRole("checkbox", { name: /ana@initech\.com/ }));
    await user.click(shown.getByRole("button", { name: "Send 1" }));

    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "approve" }]);
    expect(engine.cards.get(SECOND.id)?.status).toBe("pending");
  });

  it("with everything left out there is nothing to press", async () => {
    const { user, shown } = await openWindow();
    for (const tick of shown.getAllByRole("checkbox")) await user.click(tick);
    expect(shown.getByRole("button", { name: "Send 0" })).toBeDisabled();
  });

  it("names the one that couldn't go, which waits, while the other is sent", async () => {
    const { engine, user, shown } = await openWindow();
    const decide = engine.handlers["approval.decide"];
    engine.handlers["approval.decide"] = (params, exchange) =>
      params.approval_id === SECOND.id
        ? exchange.refuse({ code: -32602, message: "This draft changed." })
        : decide(params, exchange);
    await user.click(shown.getByRole("button", { name: "Send 2" }));

    expect(await screen.findByText(/^1 of 2 is still waiting: “Renewal”\./)).toBeVisible();
    expect(engine.cards.get(EMAIL.id)?.status).toBe("sending");
    expect(await screen.findByRole("button", { name: rowOf(SECOND.summary) })).toBeVisible();
  });
});

it("the open card stands in the first row, and goes back to its own when it is shut", () => {
  const lane = document.createElement("div");
  lane.innerHTML = `<ul class="need-rows" style="grid-template-rows: 200px 200px">${[
    "a",
    "b",
    "c",
    "d",
  ]
    .map((key) => `<li data-need-cell="${key}"></li>`)
    .join("")}</ul>`;
  document.body.append(lane);
  const cells = [...lane.querySelectorAll<HTMLElement>("li")];
  const rows = () => cells.map((cell) => cell.style.getPropertyValue("--row"));
  const kept = new Map<string, number>();
  arrange(lane, kept, 0);
  expect(rows()).toEqual(["1", "2", "1", "2"]);

  const [, second] = cells;
  if (!second) throw new Error("Four things must be laid.");
  second.dataset.leads = "";
  arrange(lane, kept, 0);
  expect(second.style.getPropertyValue("--row")).toBe("1");

  delete second.dataset.leads;
  arrange(lane, kept, 0);
  expect(second.style.getPropertyValue("--row")).toBe("2");
  lane.remove();
});

it("“handled today” is what Atlas handled on the user's own day, and the Done tab counts the same", async () => {
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  const sent = { origin: "gmail", by: { kind: "yes" as const, name: null } };
  engine.trail.records = [
    did({ id: "card:a", text: "Emailed Priya", at: minutesAgo(0), ...sent }),
    did({ id: "card:b", text: "Emailed Sam", at: minutesAgo(26 * 60), ...sent }),
  ];
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  await user.click(await screen.findByRole("tab", { name: /^Done\s*1$/ }));

  expect(screen.getByText("1 handled today")).toBeVisible();
  const today = screen.getByRole("region", { name: "Today" });
  expect(within(today).getAllByRole("listitem")).toHaveLength(1);
  expect(within(today).getByText("Emailed Priya")).toBeVisible();
});

it("the small Open on a card's top line has a whole line's height to press", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "issue", {
    title: "Atlas stopped watching Linear",
    stuck: { fix: "try_again", reason: "Linear timed out." },
    needs_you: true,
    about: {
      item: {
        app: "Linear",
        title: "ENG-92",
        ref: "ENG-92",
        link: "https://linear.app/acme/issue/ENG-92",
        state: null,
        people: [],
      },
    },
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  expect(await screen.findByRole("link", { name: "Open in Linear" })).toHaveClass(PRESS_ROOM);
});
