// A question card on Approvals.
import { act, fireEvent, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { SAY_OUT_OF_REACH_MS } from "../../src/shared/reach";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { openMainWindow, railTo, settle, shownCard, signIn, undoRunsOut } from "./open-main-window";

async function asking(question: AskedQuestion, page: "Needs you" | "Home" = "Needs you") {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "leads",
    { title: "Weekly leads", needs_you: true },
    { status: "waiting", wait_reason: "answer" },
  );
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({ question_id: "q-1", questions: [question] });
  const answers: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    answers.push(params);
    answer({ accepted: true });
  };
  const shownIn = await openMainWindow({ engine });
  if (page === "Needs you") await railTo(shownIn.user, /^Needs you/);
  const card = await shownCard(question.question);
  return { ...shownIn, engine, card, shown: within(card), answers };
}

const keysOf = (card: HTMLElement) => {
  const options = within(card).queryByRole("group");
  return within(card)
    .getAllByRole("button")
    .filter(
      (key) =>
        !options?.contains(key) &&
        key.closest("[data-question-card]") &&
        key.getAttribute("aria-label") !== "Close card",
    )
    .map((key) => key.textContent);
};

const LISTS: AskedQuestion = {
  question: "Which list should I add these 40 leads to?",
  options: ["Q4 Outbound", "Enterprise renewals", "A new list"],
  answer_kind: "choice",
  presentation: "question",
};

it("a focused card's letter key answers it with that option, with no Answer key", async () => {
  const { user, card, shown, answers } = await asking(LISTS);
  expect(
    within(shown.getByRole("group"))
      .getAllByRole("button")
      .map((option) => option.textContent),
  ).toEqual(["AQ4 Outbound", "BEnterprise renewals", "CA new list"]);
  expect(keysOf(card)).toEqual(["Not now", "Stop this task"]);

  shown.getByRole("button", { name: "Q4 Outbound" }).focus();
  await user.keyboard("b");
  await waitFor(() =>
    expect(answers).toEqual([
      { task_id: "leads", question_id: "q-1", text: "Enterprise renewals" },
    ]),
  );
});

it("one click on an option answers it, with no Answer key", async () => {
  const { user, card, shown, answers } = await asking(LISTS);
  await user.click(shown.getByRole("button", { name: "Enterprise renewals" }));
  await waitFor(() =>
    expect(answers).toEqual([
      { task_id: "leads", question_id: "q-1", text: "Enterprise renewals" },
    ]),
  );
  expect(keysOf(card)).not.toContain("Answer");
});

it("Enter on a focused option answers it", async () => {
  const { user, shown, answers } = await asking(LISTS);
  shown.getByRole("button", { name: "A new list" }).focus();
  await user.keyboard("{Enter}");
  await waitFor(() =>
    expect(answers).toEqual([{ task_id: "leads", question_id: "q-1", text: "A new list" }]),
  );
});

it("the user's own words have their box beside the options, and Answer once they are typed", async () => {
  const { user, card, shown, answers } = await asking(LISTS);
  expect(keysOf(card)).toEqual(["Not now", "Stop this task"]);
  await user.type(shown.getByRole("textbox", { name: "Your answer" }), "The partner list");
  expect(keysOf(card)).toEqual(["Answer", "Not now", "Stop this task"]);
  await user.click(shown.getByRole("button", { name: "Answer" }));
  await waitFor(() =>
    expect(answers).toEqual([{ task_id: "leads", question_id: "q-1", text: "The partner list" }]),
  );
});

it("on Home, an answer given waits with Undo on its card: another letter changes it, and Send now sends it", async () => {
  const { user, shown, answers } = await asking(LISTS, "Home");
  setPressUndoMs(60_000);
  const outbound = shown.getByRole("button", { name: "Q4 Outbound" });
  const renewals = shown.getByRole("button", { name: "Enterprise renewals" });
  await user.click(outbound);
  expect(outbound).toHaveAttribute("aria-pressed", "true");
  expect(shown.getByRole("status")).toHaveTextContent("Telling Atlas “Q4 Outbound”");
  await user.keyboard("b");
  expect(outbound).toHaveAttribute("aria-pressed", "false");
  expect(renewals).toHaveAttribute("aria-pressed", "true");
  await user.keyboard("{Escape}");
  expect(renewals).toHaveAttribute("aria-pressed", "false");
  await user.keyboard("b");
  expect(answers).toEqual([]);
  await user.click(shown.getByRole("button", { name: "Send now" }));
  await waitFor(() =>
    expect(answers).toEqual([
      { task_id: "leads", question_id: "q-1", text: "Enterprise renewals" },
    ]),
  );
});

it("with nothing focused a letter answers nothing and writes nothing on the question: it opens the ask box", async () => {
  const { user, card, shown, answers } = await asking(LISTS);
  const outbound = shown.getByRole("button", { name: "Q4 Outbound" });
  const own = shown.getByRole("textbox", { name: "Your answer" });
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  await user.keyboard("a");
  await settle();
  expect(answers).toEqual([]);
  expect(outbound).toHaveAttribute("aria-pressed", "false");
  expect(own).toHaveValue("");
  expect(card.contains(document.activeElement)).toBe(false);
  expect(document.activeElement).toHaveValue("a");
});

it("once the card has the keyboard its letters answer, and a sentence is never cut to its first letter", async () => {
  const { user, card, shown, answers } = await asking(LISTS, "Home");
  setPressUndoMs(60_000);
  act(() => card.focus());
  await user.keyboard("Ask Sam");
  expect(shown.getByRole("textbox", { name: "Your answer" })).toHaveValue("Ask Sam");
  expect(shown.getByRole("button", { name: "Q4 Outbound" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(answers).toEqual([]);
});

it("an answer that didn't go stays picked with why, and Try again sends it", async () => {
  const { user, shown, answers, engine } = await asking(LISTS);
  const take = engine.handlers["task.answer"];
  engine.handlers["task.answer"] = (_params, { refuse }) => refuse({ code: -32000, message: "" });
  await user.click(shown.getByRole("button", { name: "Q4 Outbound" }));
  expect(await shown.findByRole("alert")).toHaveTextContent(
    "Atlas couldn't take your answer. Try again in a moment.",
  );
  expect(shown.getByRole("button", { name: "Q4 Outbound" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  engine.handlers["task.answer"] = take;
  await user.click(shown.getByRole("button", { name: "Try again" }));
  await waitFor(() =>
    expect(answers).toEqual([{ task_id: "leads", question_id: "q-1", text: "Q4 Outbound" }]),
  );
});

it("an answer pulled at is not pressed", async () => {
  const { shown, answers } = await asking(LISTS);
  const option = shown.getByRole("button", { name: "Q4 Outbound" });
  const under = vi.fn(() => option);
  Object.defineProperty(document, "elementFromPoint", { value: under, configurable: true });
  try {
    fireEvent.pointerDown(option, { button: 0, buttons: 1, clientX: 10, clientY: 10 });
    fireEvent.pointerMove(option, { buttons: 1, clientX: 64, clientY: 10 });
    fireEvent.pointerUp(option, { button: 0, clientX: 64, clientY: 10 });
    fireEvent.click(option);
    await settle();
    expect(answers).toEqual([]);
  } finally {
    Reflect.deleteProperty(document, "elementFromPoint");
  }
});

it("the arrows go from answer to answer and down to the user's own words", async () => {
  const { user, shown } = await asking(LISTS);
  const option = (name: string) => shown.getByRole("button", { name });
  option("Q4 Outbound").focus();
  await user.keyboard("{ArrowRight}");
  expect(option("Enterprise renewals")).toHaveFocus();
  await user.keyboard("{ArrowRight}{ArrowLeft}{ArrowDown}");
  expect(shown.getByRole("textbox", { name: "Your answer" })).toHaveFocus();
  await user.keyboard("{ArrowUp}");
  expect(option("A new list")).toHaveFocus();
});

it("a letter no answer takes starts the user's own words", async () => {
  const { user, shown, answers } = await asking(LISTS);
  shown.getByRole("button", { name: "Q4 Outbound" }).focus();
  await user.keyboard("The partner list");
  expect(shown.getByRole("textbox", { name: "Your answer" })).toHaveValue("The partner list");
  expect(answers).toEqual([]);
});

it("a plain yes and no take Y and N", async () => {
  const { user, shown, answers } = await asking({ ...LISTS, options: ["Yes", "No, wait"] });
  shown.getByRole("button", { name: "Yes" }).focus();
  await user.keyboard("n");
  await waitFor(() =>
    expect(answers).toEqual([{ task_id: "leads", question_id: "q-1", text: "No, wait" }]),
  );
});

it("a multi-select question's picks wait for Done, which does nothing with none picked", async () => {
  const { user, shown, answers } = await asking({ ...LISTS, multi_select: true });
  const done = shown.getByRole("button", { name: "Done" });
  expect(done).toBeDisabled();
  await user.click(shown.getByRole("button", { name: "Q4 Outbound" }));
  await user.click(shown.getByRole("button", { name: "A new list" }));
  expect(answers).toEqual([]);
  await user.click(done);
  await waitFor(() =>
    expect(answers).toEqual([
      { task_id: "leads", question_id: "q-1", text: "Q4 Outbound\nA new list" },
    ]),
  );
});

it("off-chat spoken Done keeps its Undo and spoken provenance", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const { user, shown, answers, say } = await asking({ ...LISTS, multi_select: true });
    await user.click(shown.getByRole("button", { name: "Q4 Outbound" }));
    await user.click(shown.getByRole("button", { name: "A new list" }));
    await say("Done");
    expect(answers).toEqual([]);
    await undoRunsOut();
    await waitFor(() =>
      expect(answers).toEqual([
        {
          task_id: "leads",
          question_id: "q-1",
          text: "Q4 Outbound\nA new list",
          by: "spoken",
          answers: ["Q4 Outbound\nA new list"],
        },
      ]),
    );
  } finally {
    vi.useRealTimers();
  }
});

it("out of reach for 2 s, its answers and Skip wait; before that they stay", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "leads",
      { title: "Weekly leads", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          LISTS,
          { ...LISTS, question: "Which owner gets them?", options: ["Sam", "Lee"] },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const card = within(await shownCard(LISTS.question));
    const answers = () => within(card.getByRole("group")).getAllByRole("button");
    const skip = () => card.getByRole("button", { name: "Skip" });
    expect(answers().every((key) => !(key as HTMLButtonElement).disabled)).toBe(true);
    expect(skip()).toBeEnabled();

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS / 2));
    expect(answers().every((key) => !(key as HTMLButtonElement).disabled)).toBe(true);
    expect(skip()).toBeEnabled();
    await act(() => vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS / 2));
    expect(answers().every((key) => (key as HTMLButtonElement).disabled)).toBe(true);
    expect(skip()).toBeDisabled();
    expect(card.queryByText(/could not be read/)).toBeNull();
  } finally {
    signIn.verdict = "signed-in";
    vi.useRealTimers();
  }
});

it("a held letter's repeats answer nothing; its fresh press answers once", async () => {
  const { shown, answers } = await asking(LISTS);
  const option = shown.getByRole("button", { name: "Q4 Outbound" });
  option.focus();
  for (let i = 0; i < 5; i++) fireEvent.keyDown(option, { key: "b", repeat: true });
  await settle();
  expect(answers).toEqual([]);
  fireEvent.keyDown(option, { key: "b" });
  for (let i = 0; i < 5; i++) fireEvent.keyDown(option, { key: "b", repeat: true });
  await waitFor(() => expect(answers).toHaveLength(1));
  await settle();
  expect(answers).toHaveLength(1);
});
