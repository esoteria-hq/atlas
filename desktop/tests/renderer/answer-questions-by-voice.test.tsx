// Atlas's questions in a chat answered by voice (spec "Atlas's questions in a chat"): said over
// Atlas's window, one of a waiting question's options picks it, and any other words are the rep's
// own answer. Either way the answer waits out one 5-second Undo ("Telling Atlas “Current”") and
// then goes as a typed one does. A waiting question comes before the open chat.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { PromptSubmitParams, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

/** Five seconds and a little: a spoken answer's Undo running out. */
const undoRunsOut = () => act(() => vi.advanceTimersByTimeAsync(5_100));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 14, 14, 5));
});
afterEach(() => void vi.useRealTimers());

/** Every message the window sent the engine, as sent. */
const submitted = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [request.params as PromptSubmitParams] : [],
  );

function waiting(
  engine: FakeEngine,
  id: string,
  session: string,
  parent: string | null,
  on = "answer",
): void {
  const task: TaskView = {
    steps: [],
    id,
    session_id: session,
    instruction: parent ? "Compare renewal dates" : "Draft the renewal",
    parent_id: parent,
    status: "waiting",
    wait_reason: on,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(id, task);
}

/** The Acme chat, its own task waiting on the rep's answer to one question. */
async function oneQuestion(engine = new FakeEngine()) {
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  engine.seed(
    "acme",
    [
      ["rep", "Draft the renewal"],
      ["atlas", "Which version should it follow?"],
    ],
    "Acme",
  );
  engine.handlers["task.answer"] = (params, { answer, socket }) => {
    const { task_id, text } = params;
    const task = engine.tasks.get(task_id);
    if (task) engine.work.keepAnswer(task, params, socket, engine.handlers["task.questions"]);
    if (task) task.status = "ready";
    engine.seed(
      "acme",
      [
        ["rep", "Draft the renewal"],
        ["atlas", "Which version should it follow?"],
        ["rep", text],
      ],
      "Acme",
    );
    answer({ accepted: !!task });
  };
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("Which version should it follow?");
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  await within(asks).findByText("Which contract version?");
  return { ...page, engine, asks };
}

it("a said option waits out one Undo, then answers as the rep's next message, as a press does", async () => {
  const { engine, say, asks } = await oneQuestion();
  // Lit, the card prints its options as the words to say beside the voice key (FIX-SPEC-R5 R6,
  // backlog 5); they are heard as before.
  expect(asks.querySelector("[data-card-say]")).toHaveTextContent(/and say.*“Current”/);

  expect(await say("current")).toMatchObject({ kind: "acted", notice: "Telling Atlas “Current”." });

  expect(statuses()).toContain("Telling Atlas “Current” in 5 sUndo");
  expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
  expect(submitted(engine)).toEqual([]);
  await undoRunsOut();
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "task.answer").map((r) => r.params)).toEqual([
      { task_id: "t1", question_id: "q1", text: "Current", by: "spoken" },
    ]),
  );
  // The user's message is the answer, and the question stays as its settled line.
  await waitFor(() =>
    expect(
      within(sessionLog())
        .getAllByText("Current")
        .some((shown) => shown.closest("article[data-role='rep']")),
    ).toBe(true),
  );
  expect(
    within(screen.getByRole("region", { name: "Which contract version?" })).getByRole("status"),
  ).toHaveTextContent("Your answerCurrent");
  expect(submitted(engine)).toEqual([]);
});

it("other spoken words answer the question before chat and continue after Undo", async () => {
  const { engine, say } = await oneQuestion();

  expect(await say("the one we signed in March")).toEqual({ kind: "sent", to: "question" });

  expect(engine.reader.sent.at(-1)?.question_waits).toBe(true);
  expect(statuses()).toContain("Telling Atlas “the one we signed in March” in 5 sUndo");
  expect(submitted(engine)).toEqual([]);
  await undoRunsOut();
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "task.answer").map((r) => r.params)).toEqual([
      { task_id: "t1", question_id: "q1", text: "the one we signed in March", by: "spoken" },
    ]),
  );
});

it("Undo takes a said answer back: nothing goes, and the question waits again", async () => {
  const { engine, user, say } = await oneQuestion();
  await say("previous");

  await user.click(screen.getByRole("button", { name: "Undo" }));
  await undoRunsOut();

  expect(submitted(engine)).toEqual([]);
  const asks = screen.getByRole("region", { name: "Which contract version?" });
  expect(within(asks).getByRole("button", { name: "Previous" })).toBeEnabled();
  expect(await say("the March one")).toEqual({ kind: "sent", to: "question" });
});

it("a subagent's question said is answered through its task, said back, and then takes no more words", async () => {
  const engine = new FakeEngine();
  waiting(engine, "parent", "acme", null, "children");
  waiting(engine, "child", "child-session", "parent");
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: `${task_id}:v1`,
      questions: [
        {
          question: "Which contract version?",
          options: ["Current", "Previous"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const replies: unknown[] = [];
  // Taken, while the task is read as still waiting: the answer stays said back in its place.
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
  const { say } = await openMainWindow({ engine });
  await openFromRail("Acme");
  const asks = await screen.findByRole("region", { name: "Which contract version?" });
  await within(asks).findByText("Which contract version?");

  expect(await say("previous")).toMatchObject({
    kind: "acted",
    notice: "Telling Atlas “Previous”.",
  });
  await undoRunsOut();

  await waitFor(() =>
    expect(replies).toEqual([
      { task_id: "child", text: "Previous", question_id: "child:v1", by: "spoken" },
    ]),
  );
  expect(within(asks).getByRole("status")).toHaveTextContent("You said “Previous”, 2:05 pm");
  expect(await say("and what about Globex?")).toEqual({ kind: "sent", to: "chat" });
  expect(submitted(engine).map((sent) => sent.text)).toEqual(["and what about Globex?"]);
});

it("while a said answer waits out its Undo, the next words go to the open chat, not a second answer", async () => {
  const { engine, say } = await oneQuestion();
  await say("the March one");

  expect(await say("and what about Globex?")).toEqual({ kind: "sent", to: "chat" });

  await undoRunsOut();
  expect(submitted(engine).map((sent) => sent.text)).toEqual(["and what about Globex?"]);
});

it("several questions: a said option sets that question's choice as a click does, and other words go to the chat", async () => {
  const engine = new FakeEngine();
  waiting(engine, "t1", "acme", null);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q1",
      questions: [
        {
          question: "Which region?",
          options: ["India", "Europe", "Not sure"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup", "Not sure"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
  const { user, say } = await openMainWindow({ engine });
  await openFromRail("Acme");
  const asks = await screen.findByRole("region", { name: "Which region?" });
  await within(asks).findByText("Which region?");

  expect(await say("europe")).toMatchObject({ kind: "acted", notice: "Choosing “Europe”." });
  // As a pick does, it moves on to the next question.
  expect(within(asks).getByText("2 of 2")).toBeInTheDocument();
  expect(await say("startup")).toMatchObject({ kind: "acted", notice: "Choosing “Startup”." });

  expect(within(asks).getByRole("button", { name: "Startup" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(within(asks).getByRole("button", { name: "Back" }));
  expect(within(asks).getByRole("button", { name: "Europe" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(engine.reader.sent).toEqual([]);
  expect(await say("not sure")).toEqual({ kind: "sent", to: "chat" });
  expect(engine.reader.sent.at(-1)?.question_waits).toBe(false);
  expect(submitted(engine).map((sent) => sent.text)).toEqual(["not sure"]);
});

it.each(["done", "answer", "send"])(
  "several questions, each with a choice: saying %s sends the answers, as the Done key's click does",
  async (word) => {
    const engine = new FakeEngine();
    waiting(engine, "t1", "acme", null);
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q1",
        questions: [
          {
            question: "Which region?",
            options: ["India", "Europe"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
          {
            question: "Which segment?",
            options: ["Enterprise", "Startup"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
    const { say } = await openMainWindow({ engine });
    await openFromRail("Acme");
    const asks = await screen.findByRole("region", { name: "Which region?" });
    await within(asks).findByText("Which region?");
    // No line names the words: each question's options, and the send key's once each has one, are
    // heard all the same.
    expect(within(asks).queryByText("and say")).toBeNull();
    await say("europe");
    await say("startup");
    expect(within(asks).queryByText("and say")).toBeNull();

    // The key says Done; "answer" and "send", what it said before, still send them.
    expect(await say(word)).toMatchObject({ kind: "acted", notice: "Telling Atlas your answers." });
    expect(
      engine.requests
        .filter((request) => request.method === "task.answer")
        .map((request) => request.params),
    ).toEqual([
      {
        task_id: "t1",
        question_id: "q1",
        text: "Which region?: Europe\nWhich segment?: Startup",
        answers: ["Europe", "Startup"],
        by: "spoken",
      },
    ]);
    expect(within(asks).queryByRole("button", { name: "Undo" })).toBeNull();
  },
);

it("on Approvals, a routine's question said waits out one Undo, then answers its task, and is said back", async () => {
  const engine = new FakeEngine();
  const task: TaskView = {
    steps: [],
    id: "lost-access",
    session_id: "job-lost",
    instruction: "Read mail",
    parent_id: null,
    status: "waiting",
    wait_reason: "answer",
    result: "Reconnect Maya’s account",
    stop_requested: false,
    iterations: 0,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(task.id, task);
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: "mail",
    origin: { kind: "routine", id: "mail" },
    title: "Monday mail",
    scheduled_at: 1,
    task,
    needs_you: true,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
  });
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "readiness:v2",
      questions: [
        {
          question: "Reconnect Maya’s account",
          options: ["I've fixed the access", "Stop this execution"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const replies: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  const { user, say } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await screen.findByRole("region", { name: "Reconnect Maya’s account" });
  await within(card).findByRole("button", { name: "Stop this execution" });
  // Lit on arrival at Needs you (N6), it prints its option as the word to say (R6, backlog 5).
  expect(card.closest("[data-card]")?.querySelector("[data-card-say]")).toHaveTextContent(
    /and say.*“Stop this execution”/,
  );

  expect(await say("stop this execution")).toMatchObject({
    kind: "acted",
    notice: "Telling Atlas “Stop this execution”.",
    short: "Telling Atlas.",
  });

  expect(statuses()).toContain("Telling Atlas “Stop this execution” in 5 sUndo");
  expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
  await act(() => vi.advanceTimersByTimeAsync(4_000));
  expect(replies).toEqual([]);
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  await waitFor(() =>
    expect(replies).toEqual([
      { task_id: task.id, text: "Stop this execution", question_id: "readiness:v2", by: "spoken" },
    ]),
  );
  expect(await screen.findByText("You said “Stop this execution”, 2:05 pm")).toBeInTheDocument();
});
