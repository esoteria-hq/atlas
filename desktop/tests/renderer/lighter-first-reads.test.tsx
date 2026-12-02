// The two heaviest first reads ask for less, as T3 Code caps its first loads and reads the rest on
// open: the cards list each card's newest exchange of its discussion, and a card that has more
// reads it whole once open, and only the follow-ups a card draws; Routines reads each run's words
// once, a finished run's only as far as its row shows them closed, and a row opened reads the
// rest. What the window draws is the same.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { HistoryMessage, TaskView } from "../../src/contract/generated";
import { routineRun } from "./fake-atlas-work";
import { olderEngine } from "./fake-first-reads";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, shownCard } from "./open-main-window";

const message = (id: number, role: "rep" | "atlas", text: string): HistoryMessage => ({
  id,
  role,
  text,
  created_at: 1,
  parts: [],
  interrupted: false,
  compacted: false,
});

/** The user's `n`th question about the card and Atlas's answer, numbered after the ones before. */
const exchange = (n: number) => [
  message(2 * n, "rep", `Question ${n}?`),
  message(2 * n + 1, "atlas", `Answer ${n}.`),
];

const paramsOf = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).map((r) => r.params);

it("a card lists its newest exchange, and once open reads and draws its whole discussion", async () => {
  const engine = new FakeEngine();
  const work = routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", discussion: [...exchange(1), ...exchange(2), ...exchange(3)] },
    { result: "Three quiet deals." },
  );
  // execution.get waits until the test lets it answer.
  const get = engine.handlers["execution.get"];
  let answerGet = () => {};
  engine.handlers["execution.get"] = (params, exchanged) => {
    answerGet = () => get(params, exchanged);
  };
  await openMainWindow({ engine });

  const card = within(await shownCard("Monday pipeline"));
  // While the rest is read: the newest exchange, and a line saying the earlier ones are coming.
  expect(await card.findByText("Answer 3.")).toBeVisible();
  expect(card.getByText("Question 3?")).toBeVisible();
  expect(card.queryByText("Question 1?")).toBeNull();
  expect(card.getByRole("status")).toHaveTextContent("Reading 4 earlier messages");
  expect(paramsOf(engine, "execution.list")).toContainEqual({
    discussion: "newest",
    followups: "live",
  });

  answerGet();
  expect(await card.findByText("Question 1?")).toBeVisible();
  expect(card.getAllByText(/^(Question|Answer) \d/).map((line) => line.textContent)).toEqual([
    "Question 1?",
    "Answer 1.",
    "Question 2?",
    "Answer 2.",
    "Question 3?",
    "Answer 3.",
  ]);
  expect(card.queryByRole("status")).toBeNull();

  // A newer exchange lands: the card keeps what it read while it reads the rest again.
  engine.executions.set("monday-run", {
    ...work,
    discussion: [...exchange(1), ...exchange(2), ...exchange(3), ...exchange(4)],
  });
  expect(await card.findByText("Answer 4.")).toBeVisible();
  expect(card.getByText("Question 1?")).toBeVisible();
  expect(card.queryByRole("status")).toBeNull();
});

it("a question asked of an open card keeps the exchange before it on screen", async () => {
  const engine = new FakeEngine();
  const work = routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", discussion: exchange(1) },
    { result: "Three quiet deals." },
  );
  const get = engine.handlers["execution.get"];
  let answerGet = () => {};
  engine.handlers["execution.get"] = (params, exchanged) => {
    answerGet = () => get(params, exchanged);
  };
  await openMainWindow({ engine });
  const card = within(await shownCard("Monday pipeline"));
  expect(await card.findByText("Answer 1.")).toBeVisible();

  // The next list carries the new question alone; the card already has the exchange before it.
  engine.executions.set("monday-run", { ...work, discussion: [...exchange(1), ...exchange(2)] });
  expect(await card.findByText("Answer 2.")).toBeVisible();
  expect(card.getByText("Question 1?")).toBeVisible();
  expect(card.getByText("Answer 1.")).toBeVisible();
  expect(card.queryByText(/earlier message/)).toBeNull();

  answerGet();
  await waitFor(() =>
    expect(card.getAllByText(/^(Question|Answer) \d/).map((line) => line.textContent)).toEqual([
      "Question 1?",
      "Answer 1.",
      "Question 2?",
      "Answer 2.",
    ]),
  );
});

it("an engine from before asks the old way, once refused, and draws the same", async () => {
  const engine = new FakeEngine();
  olderEngine(engine);
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", discussion: [...exchange(1), ...exchange(2)] },
    { result: "Three quiet deals." },
  );
  const { user } = await openMainWindow({ engine });

  const card = within(await shownCard("Monday pipeline"));
  expect(await card.findByText("Question 1?")).toBeVisible();
  expect(card.getByText("Answer 2.")).toBeVisible();
  expect(card.queryByText(/earlier message/)).toBeNull();
  await railTo(user, "Routines");
  await screen.findByRole("heading", { level: 1, name: "Routines" });
  // Each new param was refused once on this connection, then left out.
  const asked = [...paramsOf(engine, "execution.list"), ...paramsOf(engine, "routine.list")];
  expect(asked.filter((params) => "discussion" in params || "run_results" in params)).toEqual([
    { discussion: "newest", followups: "live" },
    { run_results: false, run_words: "start" },
  ]);
  expect(asked.length).toBeGreaterThan(2);
});

it("says so when the earlier messages couldn't be read, and reads them again on Try again", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", discussion: [...exchange(1), ...exchange(2)] },
    { result: "Three quiet deals." },
  );
  const get = engine.handlers["execution.get"];
  engine.handlers["execution.get"] = (_params, { refuse }) =>
    refuse({ code: -32000, message: "Engine busy" });
  const { user } = await openMainWindow({ engine });

  const card = within(await shownCard("Monday pipeline"));
  expect(await card.findByRole("alert")).toHaveTextContent(
    "Atlas couldn't read the 2 earlier messages.",
  );
  expect(card.getByText("Answer 2.")).toBeVisible();

  engine.handlers["execution.get"] = get;
  await user.click(card.getByRole("button", { name: "Try again" }));
  expect(await card.findByText("Question 1?")).toBeVisible();
  expect(card.queryByRole("alert")).toBeNull();
});

it("Routines reads each run's words once and draws them as before", async () => {
  const engine = new FakeEngine();
  const now = Date.now() / 1000;
  const run = (id: string, at: number, result: string): TaskView => ({
    steps: [],
    id,
    session_id: `${id}-session`,
    instruction: "Go through the unread mail.",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result,
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: at,
    updated_at: at,
  });
  const found =
    "Priya Shah asked to move Thursday's pilot review to Friday morning. Marcus Lee wants the " +
    "renewal order form before his Wednesday call. Elena Ruiz sent the signed NDA back.";
  engine.routines.set("digest", {
    skipped: [],
    id: "digest",
    name: "Weekday unread mail digest",
    instruction: "Go through the unread mail.",
    description: "Picks out the unread emails from real people in your Gmail.",
    trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    // As the engine words them: each run's card words, else its result.
    run_words: {
      "found-run": { heading: "1 email worth a look", text: found },
      "older-run": { heading: null, text: "Only newsletters since Monday." },
    },
    runs: [
      run("found-run", now - 60, found),
      run("older-run", now - 3600, "Only newsletters since Monday."),
    ],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");

  // Test pair P3 (merge B1): the FE pass draws a routine as a row (REDESIGN-R5 09), not main's card;
  // the run's words main reads are the same.
  const key = await screen.findByRole("button", { name: /^Weekday unread mail digest/ });
  const card = key.closest("li") ?? key;
  expect(card).toHaveTextContent(/1 email worth a look/);
  await user.click(key);
  const sheet = await screen.findByRole("dialog", { name: "Weekday unread mail digest" });
  const runs = within(sheet).getByRole("list", { name: "Recent runs" });
  expect(runs).toHaveTextContent("Only newsletters since Monday.");
  await user.click(within(runs).getByRole("button", { name: /1 email worth a look/ }));
  expect(within(runs).getByText(found)).toBeVisible();
  await waitFor(() =>
    expect(paramsOf(engine, "routine.list")).toContainEqual({
      run_results: false,
      run_words: "start",
    }),
  );
});

it("a card whose newest question is being answered shows Atlas answering, its earlier ones left out", async () => {
  const engine = new FakeEngine();
  const followup = (id: string, status: TaskView["status"]): TaskView => ({
    steps: [],
    id,
    session_id: "discussion-monday-run",
    instruction: `Question ${id}?`,
    parent_id: null,
    status,
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: 1,
    updated_at: 1,
  });
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    {
      title: "Monday pipeline",
      discussion: [...exchange(1), ...exchange(2), message(6, "rep", "Question 3?")],
      followups: [followup("1", "completed"), followup("2", "completed"), followup("3", "running")],
    },
    { result: "Three quiet deals." },
  );
  await openMainWindow({ engine });

  const card = within(await shownCard("Monday pipeline"));
  expect(await card.findByText("Question 3?")).toBeVisible();
  expect(card.getByText("Reading your ask.")).toBeVisible();
  expect(card.queryByRole("button", { name: "Ask Atlas" })).toBeNull();
});

it("a finished run's row lists the start of its words, and opened reads and shows the rest", async () => {
  const engine = new FakeEngine();
  const at = Date.now() / 1000 - 60;
  const opening = "Priya Shah asked to move Thursday's pilot review to Friday morning. ";
  const rest = "Marcus Lee wants the renewal order form before his Wednesday call. ".repeat(6);
  const whole = `${opening}${rest}Elena Ruiz sent the signed NDA back.`;
  engine.routines.set("digest", {
    skipped: [],
    id: "digest",
    name: "Weekday unread mail digest",
    instruction: "Go through the unread mail.",
    description: "Picks out the unread emails from real people in your Gmail.",
    trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    run_words: { "found-run": { heading: "1 email worth a look", text: whole } },
    runs: [
      {
        steps: [],
        id: "found-run",
        session_id: "found-run-session",
        instruction: "Go through the unread mail.",
        parent_id: null,
        status: "completed",
        wait_reason: null,
        result: whole,
        stop_requested: false,
        iterations: 1,
        spent_usd: 0,
        created_at: at,
        updated_at: at,
      },
    ],
  });
  // routine.run_words waits until the test lets it answer.
  const read = engine.handlers["routine.run_words"];
  let answerRead = () => {};
  engine.handlers["routine.run_words"] = (params, exchanged) => {
    answerRead = () => read(params, exchanged);
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");

  // P3 (merge B1): the routine is the FE pass's row; its sheet and its runs are main's.
  await user.click(await screen.findByRole("button", { name: /^Weekday unread mail digest/ }));
  const sheet = await screen.findByRole("dialog", { name: "Weekday unread mail digest" });
  const runs = within(sheet).getByRole("list", { name: "Recent runs" });
  expect(runs).toHaveTextContent(opening.trim());
  expect(runs).not.toHaveTextContent("Elena Ruiz");

  await user.click(within(runs).getByRole("button", { name: /1 email worth a look/ }));
  expect(within(runs).getByRole("status")).toHaveTextContent("Reading the rest");
  expect(paramsOf(engine, "routine.run_words")).toEqual([
    { routine_id: "digest", task_id: "found-run" },
  ]);
  answerRead();
  expect(await within(runs).findByText(whole)).toBeVisible();
  expect(within(runs).queryByRole("status")).toBeNull();
});
