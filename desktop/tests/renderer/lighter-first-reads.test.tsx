// The two heaviest first reads ask for less, as T3 Code caps its first loads and reads the rest on
// open.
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
  const get = engine.handlers["execution.get"];
  let answerGet = () => {};
  engine.handlers["execution.get"] = (params, exchanged) => {
    answerGet = () => get(params, exchanged);
  };
  await openMainWindow({ engine });

  const card = within(await shownCard("Monday pipeline"));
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
  const asked = [...paramsOf(engine, "execution.list"), ...paramsOf(engine, "routine.list")];
  expect(asked.filter((params) => "discussion" in params || "runs" in params)).toEqual([
    { discussion: "newest", followups: "live" },
    { run_results: false, run_words: "start", runs: "newest" },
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
      runs: "newest",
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
  const read = engine.handlers["routine.run_words"];
  let answerRead = () => {};
  engine.handlers["routine.run_words"] = (params, exchanged) => {
    answerRead = () => read(params, exchanged);
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");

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

const NEWEST_RUNS = { run_results: false, run_words: "start", runs: "newest" };
const WATCHS_RUNS = { run_results: false, run_words: "start", routine_id: "watch" };

function watchWith(engine: FakeEngine, results: Record<string, string>): void {
  const now = Date.now() / 1000;
  engine.routines.set("watch", {
    skipped: [],
    id: "watch",
    name: "Partner portal watch",
    instruction: "Check the partner portal.",
    description: "Tells you what changed on the partner portal.",
    trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: Object.entries(results).map(([id, result], at) => ({
      steps: [],
      id,
      session_id: `${id}-session`,
      instruction: "Check the partner portal.",
      parent_id: null,
      status: "completed",
      wait_reason: null,
      result,
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      created_at: now - 60 - at * 3600,
      updated_at: now - 60 - at * 3600,
    })),
  });
}

const THREE_RUNS = {
  third: "Wingtip registered.",
  second: "Hooli registered.",
  first: "Initech registered.",
};

async function openWatch(user: Awaited<ReturnType<typeof openMainWindow>>["user"]) {
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Partner portal watch/ }));
  const sheet = within(await screen.findByRole("dialog", { name: "Partner portal watch" }));
  return { sheet, runs: sheet.getByRole("list", { name: "Recent runs" }) };
}

it("a routine lists its newest run, and once open reads and draws the earlier ones", async () => {
  const engine = new FakeEngine();
  watchWith(engine, THREE_RUNS);
  const list = engine.handlers["routine.list"];
  let answerRuns = () => {};
  engine.handlers["routine.list"] = (params, exchange) => {
    if (params.routine_id) answerRuns = () => list(params, exchange);
    else list(params, exchange);
  };
  const { user } = await openMainWindow({ engine });

  const { sheet, runs } = await openWatch(user);
  expect(runs).toHaveTextContent("Wingtip registered.");
  expect(runs).not.toHaveTextContent("Hooli");
  expect(sheet.getByRole("status")).toHaveTextContent("Reading its earlier runs.");
  const asked = paramsOf(engine, "routine.list");
  expect(asked.at(-1)).toEqual(WATCHS_RUNS);
  expect(asked.slice(0, -1).every((params) => "runs" in params)).toBe(true);
  expect(asked[0]).toEqual(NEWEST_RUNS);

  answerRuns();
  await waitFor(() =>
    expect(
      within(runs)
        .getAllByText(/registered/)
        .map((line) => line.textContent),
    ).toEqual(Object.values(THREE_RUNS)),
  );
  expect(sheet.queryByRole("status")).toBeNull();
});

it("the times a routine was skipped wait for the runs between them", async () => {
  const engine = new FakeEngine();
  watchWith(engine, THREE_RUNS);
  const watch = engine.routines.get("watch");
  if (!watch) throw new Error("No watch");
  const now = Date.now() / 1000;
  const skip = (hours: number) => ({ at: now - 60 - hours * 3600, reason: `Skipped ${hours} h.` });
  engine.routines.set("watch", { ...watch, skipped: [skip(-0.01), skip(0.5), skip(1.5)] });
  const list = engine.handlers["routine.list"];
  let answerRuns = () => {};
  engine.handlers["routine.list"] = (params, exchange) => {
    if (params.routine_id) answerRuns = () => list(params, exchange);
    else list(params, exchange);
  };
  const { user } = await openMainWindow({ engine });
  const { sheet, runs } = await openWatch(user);

  const said = () =>
    within(runs)
      .getAllByText(/registered|Skipped .* h/)
      .map((line) => line.textContent);
  expect(said()).toEqual(["Skipped -0.01 h.", "Wingtip registered."]);
  expect(sheet.getByText("3 skipped runs")).toBeVisible();

  answerRuns();
  await waitFor(() =>
    expect(said()).toEqual([
      "Skipped -0.01 h.",
      "Wingtip registered.",
      "Skipped 0.5 h.",
      "Hooli registered.",
      "Skipped 1.5 h.",
      "Initech registered.",
    ]),
  );
});

it("an open routine shows an earlier run's change once the engine names the routines", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });
  const { runs } = await openWatch(user);
  expect(await within(runs).findByText("Initech registered.")).toBeVisible();

  watchWith(engine, { ...THREE_RUNS, first: "Initech withdrew." });
  engine.pages.changed(["routines"]);

  expect(await within(runs).findByText("Initech withdrew.")).toBeVisible();
  expect(within(runs).queryByText("Initech registered.")).toBeNull();
});

it("says so when a routine's earlier runs couldn't be read, and reads them on Try again", async () => {
  const engine = new FakeEngine();
  watchWith(engine, THREE_RUNS);
  const list = engine.handlers["routine.list"];
  engine.handlers["routine.list"] = (params, exchange) =>
    params.routine_id
      ? exchange.refuse({ code: -32000, message: "Engine busy" })
      : list(params, exchange);
  const { user } = await openMainWindow({ engine });

  const { sheet, runs } = await openWatch(user);
  expect(await sheet.findByRole("alert")).toHaveTextContent(
    "Atlas couldn't read its earlier runs.",
  );
  expect(runs).toHaveTextContent("Wingtip registered.");

  engine.handlers["routine.list"] = list;
  await user.click(sheet.getByRole("button", { name: "Try again" }));
  expect(await within(runs).findByText("Initech registered.")).toBeVisible();
  expect(sheet.queryByRole("alert")).toBeNull();
});

it("a routine pointed at has its earlier runs by the time it opens", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const row = await screen.findByRole("button", { name: /^Partner portal watch/ });
  const histories = () =>
    paramsOf(engine, "routine.list").filter((params) => "routine_id" in params);
  expect(histories()).toEqual([]);

  await user.hover(row);
  await waitFor(() => expect(histories()).toEqual([WATCHS_RUNS]));
  await user.click(row);
  const sheet = within(await screen.findByRole("dialog", { name: "Partner portal watch" }));

  expect(sheet.getByRole("list", { name: "Recent runs" })).toHaveTextContent("Initech registered.");
  expect(sheet.queryByRole("status")).toBeNull();
  expect(histories()).toEqual([WATCHS_RUNS]);
});

it("a routine whose runs couldn't be read ahead is read as it opens, and not before", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const row = await screen.findByRole("button", { name: /^Partner portal watch/ });
  const list = engine.handlers["routine.list"];
  engine.handlers["routine.list"] = (params, exchange) =>
    params.routine_id
      ? exchange.refuse({ code: -32000, message: "Engine busy" })
      : list(params, exchange);
  const histories = () =>
    paramsOf(engine, "routine.list").filter((params) => "routine_id" in params).length;
  await user.hover(row);
  await waitFor(() => expect(histories()).toBe(1));
  engine.handlers["routine.list"] = list;

  engine.drop();
  await waitFor(() => expect(paramsOf(engine, "routine.list").at(-1)).toEqual(NEWEST_RUNS));
  expect(histories()).toBe(1);

  const { runs } = await openWatch(user);
  expect(await within(runs).findByText("Initech registered.")).toBeVisible();
});

it("a run listed as waiting that has ended says so only once its answer is in", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const watch = engine.routines.get("watch");
  if (!watch) throw new Error("No watch");
  const second = (status: TaskView["status"]) => ({
    ...watch,
    runs: (watch.runs ?? []).map((run) => (run.id === "second" ? { ...run, status } : run)),
  });
  engine.routines.set("watch", second("waiting"));
  const { user } = await openMainWindow({ engine });
  const { sheet, runs } = await openWatch(user);
  expect(await within(runs).findByText("Initech registered.")).toBeVisible();
  expect(sheet.queryByRole("status")).toBeNull();

  const list = engine.handlers["routine.list"];
  let answerRuns = () => {};
  engine.handlers["routine.list"] = (params, exchange) => {
    if (params.routine_id) answerRuns = () => list(params, exchange);
    else list(params, exchange);
  };
  engine.routines.set("watch", second("completed"));
  engine.pages.changed(["routines"]);
  expect(await sheet.findByRole("status")).toHaveTextContent("Reading its earlier runs.");

  answerRuns();
  await waitFor(() => expect(sheet.queryByRole("status")).toBeNull());
  expect(runs).toHaveTextContent("Hooli registered.");
});

it("a change while a routine is read ahead reads it again once it opens", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const row = await screen.findByRole("button", { name: /^Partner portal watch/ });
  const list = engine.handlers["routine.list"];
  let answerOld: (() => void) | undefined;
  engine.handlers["routine.list"] = (params, exchange) => {
    if (!params.routine_id) return list(params, exchange);
    const asked = engine.routines.get("watch");
    engine.handlers["routine.list"] = list;
    answerOld = () => {
      const now = engine.routines.get("watch");
      if (asked) engine.routines.set("watch", asked);
      list(params, exchange);
      if (now) engine.routines.set("watch", now);
    };
  };
  await user.hover(row);
  await waitFor(() => expect(answerOld).toBeDefined());
  watchWith(engine, { ...THREE_RUNS, first: "Initech withdrew." });
  const listsBefore = paramsOf(engine, "routine.list").length;
  engine.pages.changed(["routines"]);
  await waitFor(() => expect(paramsOf(engine, "routine.list").length).toBeGreaterThan(listsBefore));
  answerOld?.();

  const { runs } = await openWatch(user);
  expect(await within(runs).findByText("Initech withdrew.")).toBeVisible();
  expect(within(runs).queryByText("Initech registered.")).toBeNull();
});

it("a routine opened again says when the runs it kept are behind, and when they can't be read", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });
  const first = await openWatch(user);
  expect(await within(first.runs).findByText("Initech registered.")).toBeVisible();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  const list = engine.handlers["routine.list"];
  let refuseRuns = () => {};
  engine.handlers["routine.list"] = (params, exchange) => {
    if (params.routine_id)
      refuseRuns = () => exchange.refuse({ code: -32000, message: "Engine busy" });
    else list(params, exchange);
  };
  watchWith(engine, { fifth: "Umbrella registered.", fourth: "Stark registered.", ...THREE_RUNS });
  engine.pages.changed(["routines"]);
  await screen.findByText(/Umbrella registered/);
  const { sheet, runs } = await openWatch(user);
  expect(runs).toHaveTextContent("Umbrella registered.");
  expect(runs).not.toHaveTextContent("Stark");
  expect(sheet.getByRole("status")).toHaveTextContent("Reading its earlier runs.");

  refuseRuns();
  expect(await sheet.findByRole("alert")).toHaveTextContent(
    "Atlas couldn't read its earlier runs.",
  );
  expect(sheet.queryByRole("status")).toBeNull();

  engine.handlers["routine.list"] = list;
  await user.click(sheet.getByRole("button", { name: "Try again" }));
  expect(await within(runs).findByText("Stark registered.")).toBeVisible();
  expect(sheet.queryByRole("alert")).toBeNull();
});

it("an engine from before lists every run, so an opened routine asks for no more", async () => {
  const engine = new FakeEngine();
  olderEngine(engine);
  watchWith(engine, THREE_RUNS);
  const { user } = await openMainWindow({ engine });

  const { sheet, runs } = await openWatch(user);

  expect(runs).toHaveTextContent("Initech registered.");
  expect(sheet.queryByRole("status")).toBeNull();
  expect(paramsOf(engine, "routine.list").filter((params) => "routine_id" in params)).toEqual([]);
});

it("a routine with one run asks for no more once open", async () => {
  const engine = new FakeEngine();
  watchWith(engine, { only: "Wingtip registered." });
  const { user } = await openMainWindow({ engine });

  const { runs } = await openWatch(user);

  expect(runs).toHaveTextContent("Wingtip registered.");
  expect(paramsOf(engine, "routine.list").filter((params) => "routine_id" in params)).toEqual([]);
});
