// A chat's long job (ChatTaskProgress.tsx): inside Atlas's reply, whose keys wait for the job, a line
// for where it stands (never its plan as a checklist), a helper job's sign-in as the cloud computer
// card (HandOverCards.tsx), and a step Atlas couldn't confirm as a question; helper jobs and
// engine words never show.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { sayTurn } from "./fake-turn-states";
import { openMainWindow } from "./open-main-window";
import { engineDoes, openFromRail, sessionLog } from "./open-session";

const job = (overrides: Partial<TaskView>): TaskView => ({
  steps: [],
  id: "job",
  session_id: "acme",
  instruction: "Build a list of sustainability heads",
  parent_id: null,
  status: "waiting",
  wait_reason: "children",
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  ...overrides,
});

/** The Acme chat opened; its reply holds the calls `calls` (a helper's `started_by`). */
async function openAcme(engine: FakeEngine, calls?: string[]) {
  engine.seed(
    "acme",
    [
      ["rep", "Build a list of 40 sustainability heads"],
      ["atlas", "Working on it: research first."],
    ],
    "Acme",
  );
  const [, reply] = engine.stored.session("acme").messages;
  if (reply && calls) reply.call_ids = calls;
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  return page;
}

it("completed requested CRM work shows its result without asking for approval or continuation", async () => {
  const engine = new FakeEngine();
  const request = "Set Acme's next step to send pricing on Friday";
  const result = "Updated Acme's next step to send pricing on Friday.";
  engine.seed(
    "acme",
    [
      ["rep", request],
      ["atlas", result],
    ],
    "Acme",
  );
  engine.tasks.set(
    "job",
    job({
      instruction: request,
      status: "completed",
      wait_reason: null,
      result,
      steps: [
        {
          call_id: "update",
          name: "crm_change",
          doing: "Updating Acme's next step",
          did: "Updated Acme's next step",
          status: "completed",
          summary: result,
        },
      ],
    }),
  );
  await openMainWindow({ engine });
  await openFromRail("Acme");

  expect(await within(sessionLog()).findByText(result)).toBeVisible();
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(within(sessionLog()).queryByRole("region")).not.toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
  expect(engine.decisions).toMatchObject([]);
});

it("writing in the chat carries a pause on, and its card goes though the read is stale", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ wait_reason: "check-in", checkpoint: "Continue the research?" }));
  const { user } = await openAcme(engine);
  expect(await screen.findByRole("button", { name: "Keep going" })).toBeVisible();
  await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Keep going{Enter}");
  await engine.nextRun();
  expect(screen.queryByRole("button", { name: "Keep going" })).not.toBeInTheDocument();
  // The one Stop is the message box's square; the plan's line has none.
  const progress = screen.getByRole("region", { name: "Task progress" });
  expect(within(progress).queryByRole("button", { name: /Stop|Continue/ })).toBeNull();
  expect(screen.getAllByRole("button", { name: "Stop" })).toHaveLength(1);
});

// No card shows a time (the user, 2026-11-06): its top line is its kind alone.
it("a pause's card's top line shows no time", async () => {
  const engine = new FakeEngine();
  const paused = new Date(2026, 10, 2, 14, 14).getTime() / 1000;
  engine.tasks.set(
    "job",
    job({ wait_reason: "check-in", checkpoint: "Continue the research?", updated_at: paused }),
  );
  await openAcme(engine);

  await screen.findByRole("button", { name: "Keep going" });
  const card = within(sessionLog())
    .getAllByRole("region")
    .find((each) => each.textContent?.startsWith("Paused"));
  expect(card?.textContent).toMatch(/^Paused/);
  expect(card?.textContent).not.toMatch(/2:14 pm/);
});

// Live 2026-10-22: Stop and Continue on the plan's line repeated Escape and the chat itself.
it("a job working between runs leaves its reply without keys or a plan; the box's square stops it", async () => {
  const engine = new FakeEngine();
  engine.tasks.set(
    "job",
    job({
      todos: {
        offset: 0,
        revision: 1,
        total: 2,
        counts: { completed: 1, in_progress: 1 },
        next_offset: null,
        items: [
          { id: "find", text: "Find 40 heads", status: "completed", note: "" },
          { id: "check", text: "Check their emails", status: "in_progress", note: "" },
        ],
      },
    }),
  );
  engine.tasks.set(
    "helper",
    job({ id: "helper", parent_id: "job", session_id: "helper-session", status: "running" }),
  );
  const { user } = await openAcme(engine);
  const reply = (await within(sessionLog()).findByText("Working on it: research first.")).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(within(reply).queryByRole("button", { name: /copy/i })).toBeNull();
  // Its plan is Atlas's own, like its steps: no checklist, count or Stop on a line.
  expect(screen.queryByRole("region", { name: "Task progress" })).toBeNull();
  expect(sessionLog()).not.toHaveTextContent(/Check their emails|1 of 2 done/);
  expect(sessionLog()).not.toHaveTextContent(/subagent|Waiting: children/i);
  // No run goes in this window, but the job works: the message box's square stops it.
  await user.click(await screen.findByRole("button", { name: "Stop" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "session.interrupt")?.params).toEqual({
      session_id: "acme",
    }),
  );
});

it("a job working between runs keeps the orb and Status line under its reply, as a run does", async () => {
  // Live 2026-11-03 a job waiting on its helpers for six minutes, or reopened after a reload,
  // showed only the Stop key: it looked dead.
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "provider" }));
  await openAcme(engine);
  const reply = (await within(sessionLog()).findByText("Working on it: research first.")).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;
  expect(await within(reply).findByRole("status", { name: "Atlas is working" })).toBeVisible();
});

it("a turn that ended on its helpers says so on the Status line while they work", async () => {
  // Live 2026-11-09 the Nike research ran 4.5 minutes behind the orb and dots alone, until the
  // user asked "what's happening?". Now the Status line
  // reads "is running background tasks".
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "children" }));
  await openAcme(engine);
  const reply = (await within(sessionLog()).findByText("Working on it: research first.")).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;

  const line = await within(reply).findByRole("status", {
    name: "Atlas is running background tasks",
  });
  expect(line).toHaveTextContent("Running background tasks");
});

it("the helpers' Status line follows the engine's turn state: at work it shows, idle it goes", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "children" }));
  await openAcme(engine);
  const reply = (await within(sessionLog()).findByText("Working on it: research first.")).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;
  await engineDoes(() => sayTurn(engine, "acme", { state: "working" }));
  expect(
    await within(reply).findByRole("status", { name: "Atlas is running background tasks" }),
  ).toBeVisible();

  // The helpers reported and the woken run answered: the turn is over.
  await engineDoes(() => sayTurn(engine, "acme", { state: "idle", ended: "answered" }));
  await waitFor(() =>
    expect(within(reply).queryByRole("status", { name: /^Atlas / })).not.toBeInTheDocument(),
  );
});

it("a job that waits on the user's answer shows no Status line", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "answer" }));
  await openAcme(engine);
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(
    within(sessionLog()).queryByRole("status", { name: "Atlas is working" }),
  ).not.toBeInTheDocument();
});

it("Escape stops a job working between runs, but never while words wait in the box", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "children" }));
  const { user } = await openAcme(engine);
  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await screen.findByRole("button", { name: "Stop" });
  // The box wears no dot light while Atlas works: the dots drew over its words.
  expect(box.closest("form")).not.toHaveClass("dotlight");
  await user.type(box, "Only agencies under 20");
  await user.keyboard("{Escape}");
  expect(engine.requests.some((r) => r.method === "session.interrupt")).toBe(false);
  expect(box).toHaveValue("Only agencies under 20");

  await user.clear(box);
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(engine.requests.some((r) => r.method === "session.interrupt")).toBe(true),
  );
});

it("Escape does nothing while Atlas waits on the user's answer", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "answer" }));
  const { user } = await openAcme(engine);
  await screen.findByRole("textbox", { name: "Message Atlas" });
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Message Atlas" }).closest("form")).not.toHaveClass(
    "dotlight",
  );
  await user.keyboard("{Escape}");
  expect(engine.requests.some((r) => r.method === "session.interrupt")).toBe(false);
});

/** A chat whose job's helper waits for the user to sign in on its own cloud computer. */
async function helperSigningIn(human_control?: TaskView["human_control"]) {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({}));
  engine.tasks.set(
    "helper",
    job({
      id: "helper",
      parent_id: "job",
      session_id: "helper-session",
      instruction: "Read LinkedIn profiles",
      wait_reason: "sign-in",
      human_control,
      started_by: "research-call",
    }),
  );
  // Started by the reply's Task call: handed back, its card keeps its settled line there.
  const opened = await openAcme(engine, ["research-call"]);
  const card = await within(sessionLog()).findByRole("region", { name: /^Atlas needs you/ });
  return { ...opened, engine, card };
}

it("a helper job's sign-in is the cloud computer's ask card, whose Take over takes that job's computer", async () => {
  const { user, engine, card } = await helperSigningIn({
    task_id: "helper",
    purpose: "sign-in",
    reason: "Sign in to LinkedIn",
  });
  expect(within(card).getByRole("heading", { name: "Atlas needs you to sign in" })).toBeVisible();
  expect(card).toHaveTextContent("Sign in to LinkedIn");
  expect(
    within(card)
      .getAllByRole("button", { name: /^(Skip|I'm done|Take over)$/ })
      .map((key) => key.textContent),
  ).toEqual(["Skip", "I'm done", "Take over"]);
  expect(within(sessionLog()).queryByRole("button", { name: /Sign in for/ })).toBeNull();

  await user.click(within(card).getByRole("button", { name: "Take over" }));
  await waitFor(() => expect(card).toHaveTextContent("You're in control"));
  const pane = await screen.findByRole("complementary", { name: "Screen" });
  await user.click(await within(pane).findByRole("button", { name: "Hand back" }));
  // Taken over for the helper job because Atlas asked: handing back carries that job on.
  await waitFor(() =>
    expect(engine.screenControl).toEqual([
      { asked: "take_over", session: "helper-session" },
      { asked: "hand_back", session: "helper-session", continued: true },
    ]),
  );
  const line = within(sessionLog()).getByRole("region", { name: "Atlas needs you to sign in" });
  await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Done"));
  expect(line).toHaveTextContent("Sign in to LinkedIn");
});

it("a helper's verification says Atlas's words, and Skip answers it without opening the Screen", async () => {
  const { user, engine, card } = await helperSigningIn({
    task_id: "helper",
    purpose: "verification",
    reason: "Enter the code LinkedIn sent you",
  });
  expect(
    within(card).getByRole("heading", { name: "Atlas needs you to verify it's you" }),
  ).toBeVisible();
  expect(card).toHaveTextContent("Enter the code LinkedIn sent you");

  await user.click(within(card).getByRole("button", { name: "Skip" }));

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "screen.hand_back")?.params).toMatchObject({
      session_id: "helper-session",
      task_id: "helper",
      continue_session: true,
      ending: "skipped",
    }),
  );
  expect(engine.calls).not.toContain("screen.take_over");
  expect(screen.queryByRole("complementary", { name: "Screen" })).toBeNull();
  const line = within(sessionLog()).getByRole("region", {
    name: "Atlas needs you to verify it's you",
  });
  await waitFor(() => expect(within(line).getByRole("status")).toHaveTextContent("Skipped"));
});

it.each([
  {
    asked: { task_id: "helper", purpose: "sign-in", reason: "Sign in to the Vendor portal" },
    line: "Atlas needs you to sign in",
  },
  {
    asked: { task_id: "helper", purpose: "manual", reason: "Click Continue on the Vendor portal" },
    line: "Atlas needs you for a step only you can do",
  },
] as const)(
  "a helper's settled sign-in names only the step Atlas asked for, never the helper's job ($line)",
  async ({ asked, line }) => {
    const engine = new FakeEngine();
    engine.tasks.set("job", job({}));
    engine.tasks.set(
      "helper",
      job({
        id: "helper",
        parent_id: "job",
        session_id: "helper-session",
        instruction: "Open the Vendor portal, click Continue and report the page",
        status: "completed",
        wait_reason: null,
        human_control: asked,
        started_by: "task-call",
      }),
    );
    engine.cloud.keepEnding("acme", "helper", "skipped");
    engine.seed(
      "acme",
      [
        ["rep", "Build a list of 40 sustainability heads"],
        ["atlas", "Working on it: research first."],
      ],
      "Acme",
    );
    const reply = engine.stored.session("acme").messages.at(-1);
    if (reply) reply.call_ids = ["task-call"];
    await openMainWindow({ engine });
    await openFromRail("Acme");

    const card = await within(sessionLog()).findByRole("region", { name: line });
    await waitFor(() => expect(within(card).getByRole("status")).toHaveTextContent("Skipped"));
    expect(card).not.toHaveTextContent("Open the Vendor portal");
    expect(card).toHaveTextContent(asked.reason);
  },
);

it.each(["button", "Escape"] as const)(
  "an uncertain cloud command keeps %s Stop without resolving or repeating it",
  async (action) => {
    const engine = new FakeEngine();
    engine.tasks.set(
      "job",
      job({
        wait_reason: "reconciliation",
        steps: [
          {
            call_id: "command",
            name: "Shell",
            doing: "Running a command on the cloud computer",
            did: "Ran a command on the cloud computer",
            status: "uncertain",
            summary: "The cloud computer stopped answering.",
          },
        ],
      }),
    );
    const { user } = await openAcme(engine);
    expect(await screen.findByRole("region", { name: "Did this go through?" })).toBeVisible();
    const stop = await screen.findByRole("button", { name: "Stop" });
    if (action === "button") await user.click(stop);
    else {
      await user.click(screen.getByRole("textbox", { name: "Message Atlas" }));
      await user.keyboard("{Escape}");
    }
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "session.interrupt")?.params).toEqual({
        session_id: "acme",
      }),
    );
    expect(engine.requests.some((r) => r.method === "task.resolve")).toBe(false);
    expect(engine.requests.some((r) => r.method === "prompt.submit")).toBe(false);
    expect(engine.tasks.get("job")?.steps?.[0]?.status).toBe("uncertain");
  },
);

it("a helper's question set aside comes back with the toast's Undo", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({}));
  engine.tasks.set(
    "helper",
    job({ id: "helper", parent_id: "job", session_id: "helper-session", wait_reason: "answer" }),
  );
  // As the engine's chat question (atlas/api/card_attention.py): Not now sets it aside, back_now
  // brings it back, and its questions read when it is back.
  let until: number | null = null;
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q-1",
      set_aside_until: until,
      questions: [
        {
          question: "Which region should Atlas look in?",
          options: ["Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  engine.handlers["execution.attention"] = ({ action }, { answer }) => {
    until = action === "not_now" ? Date.now() / 1000 + 3600 : null;
    answer({ accepted: true, until_at: until });
  };
  const { user } = await openAcme(engine);
  const ask = await screen.findByRole("region", { name: "Which region should Atlas look in?" });
  await user.click(within(ask).getByRole("button", { name: "Not now" }));
  expect(await within(ask).findByRole("button", { name: "Bring it back now" })).toBeVisible();

  await user.click(await screen.findByRole("button", { name: /^Undo: Set aside\. Back / }));

  await waitFor(() =>
    expect(within(ask).queryByRole("button", { name: "Bring it back now" })).toBeNull(),
  );
  expect(within(ask).getByRole("button", { name: "Not now" })).toBeVisible();
  expect(
    engine.requests.filter((r) => r.method === "execution.attention").map((r) => r.params),
  ).toEqual([
    { task_id: "helper", action: "not_now", question_id: "q-1" },
    { task_id: "helper", action: "back_now", question_id: "q-1" },
  ]);
});

it("a helper's question whose Undo the engine refuses says it couldn't come back", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({}));
  engine.tasks.set(
    "helper",
    job({ id: "helper", parent_id: "job", session_id: "helper-session", wait_reason: "answer" }),
  );
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q-1",
      questions: [
        {
          question: "Which region should Atlas look in?",
          options: ["Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  engine.handlers["execution.attention"] = ({ action }, { answer }) =>
    answer(
      action === "not_now"
        ? { accepted: true, until_at: Date.now() / 1000 + 3600 }
        : { accepted: false, until_at: null },
    );
  const { user } = await openAcme(engine);
  const ask = await screen.findByRole("region", { name: "Which region should Atlas look in?" });
  await user.click(within(ask).getByRole("button", { name: "Not now" }));

  await user.click(await screen.findByRole("button", { name: /^Undo: Set aside\. Back / }));

  expect(
    await screen.findByText("Atlas couldn't bring it back, so it stays set aside."),
  ).toBeVisible();
  expect(
    within(ask).getByText("Atlas couldn't bring this question back. Try again in a moment."),
  ).toBeVisible();
  expect(within(ask).queryByText(/couldn't set this question aside/)).toBeNull();
});

it("asks whether a step it couldn't confirm went through, and records the rep's answer", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({}));
  engine.tasks.set(
    "helper",
    job({
      id: "helper",
      parent_id: "job",
      session_id: "helper-session",
      instruction: "Message Rosa Lima on LinkedIn",
      wait_reason: "reconciliation",
      steps: [
        {
          call_id: "send",
          name: "ClickElement",
          doing: "Clicking on the page",
          did: "Clicked on the page",
          status: "uncertain",
          summary: "",
        },
      ],
    }),
  );
  const { user } = await openAcme(engine);
  const ask = await screen.findByRole("region", { name: "Did this go through?" });
  expect(ask).toHaveTextContent("Did this go through: Message Rosa Lima on LinkedIn?");
  expect(sessionLog()).not.toHaveTextContent(/reconciliation|Record completed outcome/i);
  // A question card: its key answers Atlas and says so, never "Send", which is a message's yes;
  // with no Grow or Save figure behind it there is no grey Answer tag repeating the key.
  expect(within(ask).queryByRole("button", { name: /send/i })).toBeNull();
  expect(
    within(ask)
      .getAllByText("Answer")
      .filter((said) => !said.closest("button")),
  ).toEqual([]);
  await user.click(within(ask).getByRole("button", { name: "Yes, it went through" }));
  // A pick chooses; Answer tells Atlas, as on every question card.
  expect(engine.requests.some((r) => r.method === "task.resolve")).toBe(false);
  await user.click(within(ask).getByRole("button", { name: "Answer" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.resolve")?.params).toEqual({
      task_id: "helper",
      call_id: "send",
      outcome: "completed",
      receipt: "Checked by hand: it went through.",
    }),
  );
});

it.each(["stopped", "failed"] as const)(
  "a %s job offers no Continue: the rep says to go on in the chat",
  async (status) => {
    const engine = new FakeEngine();
    engine.tasks.set("job", job({ status, wait_reason: null }));
    await openAcme(engine);
    await waitFor(() => expect(engine.calls).toContain("task.list"));
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
  },
);

it("a Check-in says Atlas is checking in, offers Keep going on its card, and leaves its words to the reply", async () => {
  const engine = new FakeEngine();
  const words = "So far I've found 12 heads; 28 are left. Shall I keep going?";
  engine.tasks.set(
    "job",
    job({ wait_reason: "check-in", checkpoint: words, checkpoint_generation: 3, result: words }),
  );
  const { user } = await openAcme(engine);
  const progress = await screen.findByRole("region", { name: "Task progress" });
  expect(progress).toHaveTextContent("Atlas is checking in");
  expect(progress).not.toHaveTextContent("Shall I keep going?");
  expect(within(progress).queryByRole("button", { name: "Continue" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Keep going" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "job",
    }),
  );
});

it("a campaign waiting for its Atlas mailboxes says they are getting ready, never the engine's word", async () => {
  const engine = new FakeEngine();
  engine.tasks.set(
    "job",
    job({
      wait_reason: "mailboxes",
      todos: {
        offset: 0,
        revision: 1,
        total: 2,
        counts: { completed: 1, pending: 1 },
        next_offset: null,
        items: [
          { id: "write", text: "Write each person's emails", status: "completed", note: "" },
          { id: "launch", text: "Launch the campaign", status: "pending", note: "" },
        ],
      },
    }),
  );
  await openAcme(engine);
  const progress = await screen.findByRole("region", { name: "Task progress" });
  expect(progress).toHaveTextContent("Waiting for the Atlas mailboxes to get ready");
  expect(progress).not.toHaveTextContent("1 of 2 done");
  expect(sessionLog()).not.toHaveTextContent(/Waiting: mailboxes/);
});

it("shows the answer keys once the job is done, never while it still works", async () => {
  // Live 2026-10-18 the thumbs sat under a long job's first part while it worked on below.
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "running", wait_reason: null }));
  await openAcme(engine);
  const reply = (await within(sessionLog()).findByText("Working on it: research first.")).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(within(reply).queryByRole("button", { name: "Good answer" })).toBeNull();
  expect(within(reply).queryByRole("button", { name: /copy/i })).toBeNull();

  engine.tasks.set("job", job({ status: "completed", wait_reason: null }));
  expect(await within(reply).findByRole("button", { name: "Good answer" })).toBeVisible();
  expect(within(reply).getByRole("button", { name: /copy/i })).toBeVisible();
});

it("shows the answer keys while the job waits on the user's answer", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "waiting", wait_reason: "answer" }));
  await openAcme(engine);
  const reply = within(sessionLog())
    .getByText("Working on it: research first.")
    .closest("article[data-role='atlas']") as HTMLElement;
  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(await within(reply).findByRole("button", { name: "Good answer" })).toBeVisible();
});

it("words written in the step that asks show once, though the run ends saying them", async () => {
  const engine = new FakeEngine();
  const { user } = await openAcme(engine);
  await user.type(
    screen.getByRole("textbox", { name: "Message Atlas" }),
    "Do outreach for me{Enter}",
  );
  const run = await engine.nextRun();
  const said = "I found the product story, but no current target segment.";
  await engineDoes(() => {
    run.delta(said);
    run.toolStart("ask", "ask_user", {}, { doing: "Asking you", did: "Asked you" });
    run.toolComplete("ask", "ask_user", true, "");
    run.complete(said, { beforeSteps: true });
  });
  await waitFor(() => expect(within(sessionLog()).getAllByText(said)).toHaveLength(1));
});

it("shows the keys of a reply that failed, even while the job reads as working", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "running", wait_reason: null }));
  await openAcme(engine);
  const run = engine.continueElsewhere("acme");
  await engineDoes(() =>
    run.toolStart("look", "web_search", {}, { doing: "Looking it up", did: "Looked it up" }),
  );
  await engineDoes(() => run.fail("The model provider is unavailable."));
  const reply = (await within(sessionLog()).findByText(/model provider is unavailable/)).closest(
    "article[data-role='atlas']",
  ) as HTMLElement;
  expect(within(reply).getByRole("button", { name: "Ask it again" })).toBeVisible();
});

// Live 2026-11-09 (run 2026-11-09-04-13-52-17): a run held by Forget everything showed the moving
// dots beside its waiting line, and an answer clicked on a question card showed only the dots.
const HELD = "Atlas will start on this once Forget everything has finished.";

it("a job Forget everything holds says so once, with no working dots, and the box's square stops it", async () => {
  const engine = new FakeEngine();
  engine.tasks.set("job", job({ status: "ready", wait_reason: null, held_line: HELD }));
  const { user } = await openAcme(engine);

  expect(await within(sessionLog()).findByText(HELD)).toBeVisible();
  expect(within(sessionLog()).queryByRole("status", { name: "Atlas is working" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Stop" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "session.interrupt")?.params).toEqual({
      session_id: "acme",
    }),
  );
});

it("a held job's line shows once when the run's ending already said it", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "What is in this picture?"],
      ["atlas", HELD],
    ],
    "Acme",
  );
  engine.tasks.set("job", job({ status: "ready", wait_reason: null, held_line: HELD }));
  await openMainWindow({ engine });
  await openFromRail("Acme");

  await waitFor(() => expect(engine.calls).toContain("task.list"));
  expect(await within(sessionLog()).findAllByText(HELD)).toHaveLength(1);
  expect(within(sessionLog()).queryByRole("status", { name: "Atlas is working" })).toBeNull();
});

it("an answer held by Forget everything shows the line under the user's answer", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "Draft the Acme renewal"],
      ["atlas", "Which contract version should the renewal follow?"],
      ["rep", "Current"],
    ],
    "Acme",
  );
  engine.tasks.set("job", job({ status: "ready", wait_reason: null, held_line: HELD }));
  await openMainWindow({ engine });
  await openFromRail("Acme");

  expect(await within(sessionLog()).findByText(HELD)).toBeVisible();
  expect(within(sessionLog()).queryByRole("status", { name: "Atlas is working" })).toBeNull();
});
