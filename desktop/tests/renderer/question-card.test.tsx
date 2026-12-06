// A question card on Approvals (issue card-parity 08): lettered options, one pick or its letter key
// answering a single-choice question after the click's Undo (0 in tests), "Something else…" opening
// the user's own words with Answer, and a multi-select question's picks waiting for Done.
import { act, fireEvent, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, railTo, shownCard, signIn } from "./open-main-window";

/** Approvals with one piece of work waiting on `question`; every answer it was sent. */
async function asking(question: AskedQuestion) {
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
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = await shownCard(question.question);
  return { ...page, card, shown: within(card), answers };
}

/** The card's keys, as their words, in order: none of its options. */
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
  ).toEqual(["AQ4 Outbound", "BEnterprise renewals", "CA new list", "DSomething else…"]);
  expect(keysOf(card)).toEqual(["Not now", "Stop"]);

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

it("Something else opens the user's own words, which Answer sends", async () => {
  const { user, card, shown, answers } = await asking(LISTS);
  await user.click(shown.getByRole("button", { name: "Something else…" }));
  expect(keysOf(card)).toEqual(["Not now", "Stop", "Answer"]);
  await user.type(shown.getByRole("textbox", { name: "Your answer" }), "The partner list");
  await user.click(shown.getByRole("button", { name: "Answer" }));
  await waitFor(() =>
    expect(answers).toEqual([{ task_id: "leads", question_id: "q-1", text: "The partner list" }]),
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
    await act(() => vi.advanceTimersByTimeAsync(5_100));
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

// R192 (merge B2): out of reach, a question card's answers and Skip wait as main keys do, on RN2's
// 2 s clock; a drop shorter than that leaves them as they were.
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
    await act(() => vi.advanceTimersByTimeAsync(1_900));
    expect(answers().every((key) => !(key as HTMLButtonElement).disabled)).toBe(true);
    expect(skip()).toBeEnabled();
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(answers().every((key) => (key as HTMLButtonElement).disabled)).toBe(true);
    expect(skip()).toBeDisabled();
    // Nothing false is said meanwhile: no problem line on the card.
    expect(card.queryByText(/could not be read/)).toBeNull();
  } finally {
    signIn.verdict = "signed-in";
    vi.useRealTimers();
  }
});

// F4 (SAFETY-READ-B1): a question's letter keys act on a fresh press only; a held letter's repeats
// answer nothing.
it("a held letter's repeats answer nothing; its fresh press answers once", async () => {
  const { shown, answers } = await asking(LISTS);
  const option = shown.getByRole("button", { name: "Q4 Outbound" });
  option.focus();
  for (let i = 0; i < 5; i++) fireEvent.keyDown(option, { key: "b", repeat: true });
  await new Promise((done) => setTimeout(done, 100));
  expect(answers).toEqual([]);
  fireEvent.keyDown(option, { key: "b" });
  for (let i = 0; i < 5; i++) fireEvent.keyDown(option, { key: "b", repeat: true });
  await waitFor(() => expect(answers).toHaveLength(1));
  await new Promise((done) => setTimeout(done, 100));
  expect(answers).toHaveLength(1);
});
