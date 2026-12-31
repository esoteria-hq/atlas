// A question Atlas suggests an answer to, on its card and on its row in Needs you.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, railTo, shownCard } from "./open-main-window";

const WHY = "Priya asked for Thursday in her last email";
const DAY: AskedQuestion = {
  question: "Which day should the demo move to?",
  options: ["Friday", "Thursday"],
  answer_kind: "choice",
  presentation: "question",
  option_details: { Thursday: { description: WHY, style: "primary" } },
};
const LIST: AskedQuestion = {
  question: "Which list gets these leads?",
  options: ["Outbound", "Renewals"],
  answer_kind: "choice",
  presentation: "question",
};

/** Needs you with two questions: `LIST` open at the top, `second` a row under it. */
async function twoQuestions(second: AskedQuestion) {
  const engine = new FakeEngine();
  const asks = { id: "q-demo", question: second };
  const waits = { status: "waiting", wait_reason: "answer" } as const;
  atlasWork(engine, "demo", { title: "Demo", needs_you: true, scheduled_at: 1 }, waits);
  atlasWork(engine, "leads", { title: "Leads", needs_you: true, scheduled_at: 2 }, waits);
  engine.handlers["task.questions"] = (params, { answer }) =>
    answer(
      params.task_id === "demo"
        ? { question_id: asks.id, questions: [asks.question] }
        : { question_id: "q-leads", questions: [LIST] },
    );
  const answers: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    answers.push(params);
    answer({ accepted: true });
  };
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await shownCard(LIST.question);
  const row = await waitFor(() => {
    const found = document.querySelector<HTMLElement>('[data-need-row="work:demo"]')?.closest("li");
    if (!found?.textContent?.includes(second.question)) throw new Error("no row yet");
    return found;
  });
  return { ...page, engine, asks, row, answers };
}

afterEach(() => setPressUndoMs(0));

describe("a suggested answer", () => {
  it("is marked on the card, with the fact behind it, and no other option is", async () => {
    const { user, row } = await twoQuestions(DAY);
    await user.click(within(row).getByRole("button", { name: /^Which day/ }));
    const card = within(await shownCard(DAY.question));
    expect(card.getByRole("button", { name: /Thursday/ })).toHaveTextContent("Suggested");
    expect(card.getByRole("button", { name: /Thursday/ })).toHaveAccessibleDescription(WHY);
    expect(card.getByRole("button", { name: /Friday/ })).not.toHaveTextContent("Suggested");
  });

  it("is said on its tile with the reason, and its key there answers after the Undo", async () => {
    const { user, row, answers } = await twoQuestions(DAY);
    expect(row).toHaveTextContent(`Suggested: Thursday · ${WHY}`);
    setPressUndoMs(UNDO_MS);
    await user.click(within(row).getByRole("button", { name: "Thursday" }));
    expect(screen.getByText("Telling Atlas “Thursday”.")).toBeVisible();
    expect(answers).toEqual([]);

    await user.click(screen.getByRole("button", { name: /^Undo/ }));
    const back = await shownCard(DAY.question);
    expect(answers).toEqual([]);

    act(() => setPressUndoMs(0));
    await user.click(within(back).getByRole("button", { name: /Thursday/ }));
    await waitFor(() =>
      expect(answers).toEqual([{ task_id: "demo", question_id: "q-demo", text: "Thursday" }]),
    );
  });

  it("never outlives its question: a new one asked while the app was away takes its place", async () => {
    const { engine, asks, row } = await twoQuestions(DAY);
    asks.id = "q-demo-2";
    asks.question = { ...LIST, question: "Who joins the demo?", options: ["Marta", "Dev"] };
    await act(async () => engine.drop());
    await waitFor(() => expect(row).toHaveTextContent("Who joins the demo?"));
    expect(row).not.toHaveTextContent("Suggested");
    expect(within(row).queryByRole("button", { name: "Thursday" })).toBeNull();
  });

  it.each<[string, AskedQuestion]>([
    ["none suggested", { ...DAY, option_details: {} }],
    ["the one that destroys something", { ...DAY, danger: "Thursday" }],
    ["a question that takes several", { ...DAY, multi_select: true }],
  ])("gives the row no answer key: %s", async (_, question) => {
    const { row } = await twoQuestions(question);
    expect(row).not.toHaveTextContent("Suggested");
    expect(within(row).queryByRole("button", { name: "Thursday" })).toBeNull();
  });
});
