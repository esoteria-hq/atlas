// Source event routines keep their trigger and controls visible in the whole main window.
import { screen, within, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { DEV_SERVER, openMainWindow, railTo } from "./open-main-window";

it("shows a source-change routine without inventing a clock schedule", async () => {
  const engine = new FakeEngine();
  engine.routines.set("po-event", {
    id: "po-event",
    name: "PO invoice",
    instruction: "Prepare the invoice handoff",
    trigger: {
      kind: "event",
      source: "slack.thread",
      connection_id: "slack-account",
      resource: "C0DEAL:123",
    },
    timezone: "UTC",
    next_at: null,
    enabled: true,
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^PO invoice/ }));
  expect(
    within(screen.getByRole("dialog", { name: "PO invoice" })).getByText("On a source change"),
  ).toBeInTheDocument();
  expect(screen.queryByText("Once")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
});

it("says who and what an email routine waits for", async () => {
  const engine = new FakeEngine();
  engine.routines.set("kofi-mail", {
    id: "kofi-mail",
    name: "Field visit replies",
    instruction: "Summarise the reply",
    trigger: {
      kind: "event",
      source: "mail.changed",
      connection_id: "google-account",
      sent_by: ["Kofi", "acme.com"],
      about: "Replies about the field visit dates",
    },
    timezone: "UTC",
    next_at: null,
    enabled: true,
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Field visit replies/ }));
  expect(
    within(screen.getByRole("dialog", { name: "Field visit replies" })).getByText(
      "On a source change, from Kofi or acme.com, about “Replies about the field visit dates”",
    ),
  ).toBeInTheDocument();
});

it("reads who and what a new email routine waits for and saves them with its trigger", async () => {
  const engine = new FakeEngine();
  const trigger = {
    kind: "event" as const,
    source: "mail.changed" as const,
    connection_id: "google-account",
    resource: null,
    event_kinds: [],
    sent_by: ["Kofi"],
    about: "Replies about the field visit dates",
  };
  engine.handlers["routine.read"] = (_params, { answer }) =>
    answer({
      name: "Field visit replies",
      description: "Summarise Kofi's replies about the field visit",
      task: "Summarise the reply",
      trigger,
      schedule_said: "On a source change",
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(
    await screen.findByRole("button", { name: /^Say a routine and Atlas sets it up/ }),
  );
  const drawer = within(await screen.findByRole("dialog", { name: "New routine" }));
  await user.type(
    drawer.getByRole("textbox", { name: "What should Atlas do, and when?" }),
    "When Kofi emails about the field visit dates, summarise it",
  );
  expect(await drawer.findByText("Kofi")).toBeInTheDocument();
  expect(drawer.getByText("“Replies about the field visit dates”")).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("button", { name: "Create routine" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Create routine" }));
  await waitFor(() => expect(engine.routines.size).toBe(1));
  const [saved] = engine.routines.values();
  expect(saved?.trigger).toEqual(trigger);
});

/** New routine with Atlas reading the user's sentence as an exact event workflow. */
async function newEventRoutine(engine: FakeEngine) {
  engine.handlers["routine.read"] = (_params, { answer }) =>
    answer({
      name: "PO invoice",
      description: "Prepare the invoice on a PO reply",
      task: "Prepare the invoice",
      trigger: {
        kind: "event",
        source: "slack.thread",
        connection_id: "slack-account",
        resource: "C0DEAL:123",
      },
      schedule_said: "On a source change",
    });
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Routines");
  await page.user.click(
    await screen.findByRole("button", { name: /^Say a routine and Atlas sets it up/ }),
  );
  const drawer = await screen.findByRole("dialog", { name: "New routine" });
  await page.user.type(
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    "Prepare the invoice when the exact PO conversation changes",
  );
  await waitFor(() => expect(screen.getByRole("button", { name: "Create routine" })).toBeEnabled());
  await page.user.click(screen.getByRole("button", { name: "Create routine" }));
  return { ...page, drawer };
}

it("saves an exact event workflow at once, with no timer and no card to confirm", async () => {
  const engine = new FakeEngine();
  await newEventRoutine(engine);

  await waitFor(() => expect(engine.routines.size).toBe(1));
  const [saved] = engine.routines.values();
  expect(saved?.trigger).toEqual({
    kind: "event",
    source: "slack.thread",
    connection_id: "slack-account",
    resource: "C0DEAL:123",
  });
  expect(saved?.enabled).toBe(true);
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "New routine" })).toBeNull());
  expect(engine.requests.map((request) => request.method)).not.toContain("routine.confirm");
});

it("sets up a routine with no Project to choose and none sent", async () => {
  const engine = new FakeEngine();
  const { drawer } = await newEventRoutine(engine);

  expect(within(drawer).queryByText(/Project/)).not.toBeInTheDocument();
  await waitFor(() => expect(engine.routines.size).toBe(1));
  const saves = engine.requests.filter((request) => request.method === "routine.save");
  expect(saves).toHaveLength(1);
  expect(saves[0]?.params).not.toHaveProperty("project_ids");
});

it("says why Atlas refused to save, and keeps the sheet open", async () => {
  const engine = new FakeEngine();
  engine.handlers["routine.save"] = (_params, { refuse }) =>
    refuse({ code: -32602, message: "Connect or reconnect the selected account: Slack" });
  const { drawer } = await newEventRoutine(engine);

  expect(
    await within(drawer).findByText("Connect or reconnect the selected account: Slack"),
  ).toBeInTheDocument();
  expect(engine.routines.size).toBe(0);
});

it("keeps webhook secrets transient and waits for a verified delivery before enabling", async () => {
  const engine = new FakeEngine();
  engine.routines.set("custom-po", {
    id: "custom-po",
    name: "Custom PO",
    instruction: "Prepare its invoice",
    trigger: { kind: "event", source: "custom.webhook" },
    timezone: "UTC",
    next_at: null,
    enabled: false,
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: /^Custom PO/ }));
  await user.click(await screen.findByRole("button", { name: "Create signed webhook" }));
  const secret = await screen.findByLabelText(/Signing secret/);
  expect(secret).toHaveAttribute("type", "password");
  expect(screen.getByRole("button", { name: "Enable verified workflow" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Show signing secret" }));
  expect(secret).toHaveAttribute("type", "text");
  const binding = [...engine.sourceSetups.webhooks.values()][0];
  if (!binding) throw new Error("Expected a configured webhook");
  binding.verified = true;
  await user.click(screen.getByRole("button", { name: "Check test delivery" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Enable verified workflow" })).toBeEnabled(),
  );
  await user.click(screen.getByRole("button", { name: "Enable verified workflow" }));
  await waitFor(() => expect(engine.routines.get("custom-po")?.enabled).toBe(true));
  await user.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByLabelText(/Signing secret/)).not.toBeInTheDocument();
});

it("says so when the callback's server can't be read, keeping the rest of webhook setup", async () => {
  const engine = new FakeEngine();
  engine.routines.set("custom-po", {
    id: "custom-po",
    name: "Custom PO",
    instruction: "Prepare its invoice",
    trigger: { kind: "event", source: "custom.webhook" },
    timezone: "UTC",
    next_at: null,
    enabled: false,
    runs: [],
    skipped: [],
  });
  let unreadable = false;
  const { user } = await openMainWindow({
    engine,
    bridge: {
      connection: async () => {
        if (unreadable) throw new Error("main is gone");
        return DEV_SERVER;
      },
    },
  });
  await railTo(user, "Routines");
  unreadable = true;
  await user.click(await screen.findByRole("button", { name: /^Custom PO/ }));
  const setup = within(await screen.findByRole("region", { name: "Webhook setup" }));
  expect(await setup.findByRole("alert")).toHaveTextContent(
    "Atlas couldn't read its server address",
  );
  expect(setup.getByRole("button", { name: "Create signed webhook" })).toBeEnabled();
});

it("shows the next workflow choice page as a fresh question card even if its clock is unchanged", async () => {
  const engine = new FakeEngine();
  const task = {
    id: "owner-choice",
    session_id: "choice-session",
    instruction: "Choose a matching workflow",
    parent_id: null,
    status: "waiting" as const,
    wait_reason: "answer" as const,
    result: "Choose one workflow",
    stop_requested: false,
    iterations: 0,
    limit_usd: 5,
    spent_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(task.id, task);
  engine.executions.set(task.id, {
    id: task.id,
    routine_id: null,
    origin: { kind: "event", id: "receipt" },
    title: "Choose workflow",
    scheduled_at: 1,
    task,
    needs_you: true,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
  });
  let page = 0;
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: `event-owner:receipt:${page}`,
      accepts_files: false,
      questions: [
        {
          question: page === 0 ? "Choose a workflow" : "Choose from the remaining workflows",
          options:
            page === 0 ? ["One", "Two", "Three", "Show more workflows"] : ["Four", "Five", "Six"],
          answer_kind: "choice",
        } as AskedQuestion,
      ],
    });
  const answers: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    answers.push(params);
    if (params.text === "Show more workflows") page = 1;
    answer({ accepted: true });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "Choose a workflow" }));
  const { setPressUndoMs } = await import("../../src/renderer/store/voice");
  setPressUndoMs(0);
  await user.click(await card.findByRole("button", { name: "Show more workflows" }));
  await waitFor(() => expect(answers).toHaveLength(1));
  const next = within(
    await screen.findByRole("region", { name: "Choose from the remaining workflows" }),
  );
  await user.click(await next.findByRole("button", { name: "Six" }));
  await waitFor(() => expect(answers).toHaveLength(2));
  expect(answers[1]).toMatchObject({
    task_id: task.id,
    question_id: "event-owner:receipt:1",
    text: "Six",
  });
  expect(engine.executions.size).toBe(1);
  expect(engine.calls).not.toContain("prompt.submit");
});

// A routine saved in a chat shows no card there (the user, 2026-11-06); Routines says when it runs.
it("an event routine saved in a chat shows no card there", async () => {
  const engine = new FakeEngine();
  engine.seed("event-chat", [["rep", "Use the selected Slack thread"]], "Event setup");
  engine.routineSavedIn("event-chat", {
    id: "handoff",
    name: "Buyer handoff",
    instruction: "Prepare the invoice handoff",
    trigger: {
      kind: "event",
      source: "slack.thread",
      connection_id: "slack-account",
      resource: "C0DEAL:123",
    },
    timezone: "UTC",
    next_at: null,
    enabled: true,
    runs: [],
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Event setup" }));
  expect(await screen.findByRole("heading", { level: 1 })).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Buyer handoff" })).toBeNull();
});
