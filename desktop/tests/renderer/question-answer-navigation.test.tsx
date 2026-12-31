// A question's accepted answer survives route changes and stays with its exact question and files.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { TaskQuestionsResult, TaskView } from "../../src/contract/generated";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, undoRunsOut } from "./open-main-window";

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

/** The note's: the answered card is gone while it can be taken back. */
const undoKey = () =>
  screen.getByRole("button", { name: "Undo: Telling Atlas “Use current pricing.”" });

async function waitingQuestion() {
  const engine = new FakeEngine();
  engine.seed("globex", [["rep", "Review Globex"]], "Globex");
  const task: TaskView = {
    steps: [],
    id: "pricing",
    session_id: "event-pricing",
    instruction: "Prepare the proposal",
    parent_id: null,
    status: "waiting",
    wait_reason: "answer",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(task.id, task);
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: null,
    origin: { kind: "event", id: task.id },
    title: "Pilot pricing",
    scheduled_at: 1,
    task,
    needs_you: true,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    disposition: { kind: "active" },
  });
  const question: TaskQuestionsResult = {
    question_id: "price-v1",
    accepts_files: true,
    files: [{ id: "pricing-file", name: "pricing.txt", media_type: "text/plain", size: 46 }],
    questions: [
      {
        question: "What is the current price?",
        options: [],
        answer_kind: "text",
        presentation: "question",
      },
    ],
  };
  engine.handlers["task.questions"] = (_params, { answer }) => answer(structuredClone(question));
  engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: true });
  const page = await openMainWindow({ engine });
  setPressUndoMs(5_000);
  await railTo(page.user, /^Needs you/);
  const card = await screen.findByRole("region", { name: "What is the current price?" });
  await within(card).findByText("pricing.txt");
  await page.user.type(
    within(card).getByRole("textbox", { name: "Your answer" }),
    "Use current pricing.",
  );
  await page.user.click(within(card).getByRole("button", { name: "Answer" }));
  expect(undoKey()).toBeInTheDocument();
  return { ...page, engine, task, question };
}

const answers = (engine: FakeEngine) =>
  engine.requests
    .filter((request) => request.method === "task.answer")
    .map((request) => request.params);

it.each(["Home", "Settings"])(
  "answers exactly once with its files after leaving for %s",
  async (page) => {
    const { engine, user } = await waitingQuestion();
    await railTo(user, page);
    expect(answers(engine)).toEqual([]);
    await undoRunsOut();
    await waitFor(() =>
      expect(answers(engine)).toEqual([
        {
          task_id: "pricing",
          question_id: "price-v1",
          text: "Use current pricing.",
          file_ids: ["pricing-file"],
        },
      ]),
    );
    await railTo(user, /^Needs you/);
    await undoRunsOut();
    expect(answers(engine)).toHaveLength(1);
  },
);

it("the note's Undo cancels it from any page, and the question waits again", async () => {
  const { engine, user } = await waitingQuestion();
  await railTo(user, "Settings");
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  await user.click(undoKey());
  await railTo(user, /^Needs you/);
  expect(await screen.findByRole("region", { name: "What is the current price?" })).toBeVisible();
  await undoRunsOut();
  expect(answers(engine)).toEqual([]);
});

it.each(["replacement", "stopped", "set aside"])(
  "does not answer a question that was %s while off screen",
  async (change) => {
    const { engine, user, question, task } = await waitingQuestion();
    await railTo(user, "Settings");
    if (change === "replacement") question.question_id = "price-v2";
    if (change === "stopped")
      engine.tasks.set(task.id, { ...task, status: "stopped", stop_requested: true });
    if (change === "set aside") question.set_aside_until = Date.now() / 1_000 + 3_600;
    await undoRunsOut();
    expect(answers(engine)).toEqual([]);
  },
);

it("a disconnect cancels a held answer rather than replaying it on a later connection", async () => {
  const { engine, user } = await waitingQuestion();
  await railTo(user, "Settings");
  act(() => engine.drop());
  await undoRunsOut();
  expect(answers(engine)).toEqual([]);
});

it("keeps frozen files and original task while a preflight finishes over another chat", async () => {
  const { engine, user, question } = await waitingQuestion();
  await railTo(user, "Settings");
  let release: (() => void) | undefined;
  engine.handlers["task.questions"] = (_params, { answer }) => {
    release = () => answer(structuredClone(question));
  };
  await undoRunsOut();
  expect(release).toBeDefined();
  question.files?.push({ id: "later-file", name: "later.txt", media_type: "text/plain", size: 1 });
  await user.click(await screen.findByRole("button", { name: "Globex" }));
  await screen.findByRole("heading", { name: "Globex" });
  await act(async () => release?.());
  await waitFor(() =>
    expect(answers(engine)).toEqual([
      {
        task_id: "pricing",
        question_id: "price-v1",
        text: "Use current pricing.",
        file_ids: ["pricing-file"],
      },
    ]),
  );
  expect(screen.getByRole("heading", { name: "Globex" })).toBeInTheDocument();
  expect(engine.requests.filter((request) => request.method === "prompt.submit")).toEqual([]);
});

it("a disconnect during the preflight cannot submit after the new socket opens", async () => {
  const { engine, user, question } = await waitingQuestion();
  await railTo(user, "Settings");
  let release: (() => void) | undefined;
  engine.handlers["task.questions"] = (_params, { answer }) => {
    release = () => answer(structuredClone(question));
  };
  await undoRunsOut();
  expect(release).toBeDefined();
  act(() => engine.drop());
  await act(async () => release?.());
  await undoRunsOut();
  expect(answers(engine)).toEqual([]);
});

it("refreshes a same-clock durable task's next wait immediately after its held answer is accepted", async () => {
  const { engine, task, question } = await waitingQuestion();
  engine.handlers["task.answer"] = (_params, { answer }) => {
    const next: TaskView = { ...task, wait_reason: "check-in" };
    engine.tasks.set(task.id, next);
    const work = engine.executions.get(task.id);
    if (work) engine.executions.set(task.id, { ...work, task: next });
    question.question_id = null;
    question.questions = [];
    answer({ accepted: true });
  };
  await undoRunsOut();
  await waitFor(() => expect(answers(engine)).toHaveLength(1));
  expect(await screen.findByRole("button", { name: "Continue" })).toBeEnabled();
  expect(engine.tasks.get(task.id)?.updated_at).toBe(task.updated_at);
});

it("says so when the engine refuses the held answer", async () => {
  const { engine } = await waitingQuestion();
  engine.handlers["task.answer"] = (_params, { answer }) => answer({ accepted: false });
  await undoRunsOut();
  expect(
    await screen.findAllByText(
      "That question changed before your answer went. Check it and answer again.",
    ),
  ).not.toHaveLength(0);
});
