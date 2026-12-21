// A message whose connection dropped before Atlas answered.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
import { KEPT_MS } from "../../src/shared/request-keys";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, said, sessionLog, wait } from "./open-session";

const NOT_SENT = "This message didn't reach Atlas. Send it again.";
const REFUSED = /Atlas couldn't take this message/;

const sentUnder = (engine: FakeEngine) =>
  engine.requests.flatMap(({ method, params }) =>
    method === "prompt.submit" || method === "prompt.status"
      ? [`${method} ${(params as RpcMethods["prompt.status"]["params"]).client_message_id ?? ""}`]
      : [],
  );

function dropsTheAnswer(engine: FakeEngine) {
  const submit = engine.handlers["prompt.submit"];
  engine.handlers["prompt.submit"] = (params, exchange) =>
    submit(params, { ...exchange, answer: () => exchange.socket.lose() });
}

function dropsTheMessage(engine: FakeEngine) {
  const submit = engine.handlers["prompt.submit"];
  engine.handlers["prompt.submit"] = (_params, { socket }) => {
    engine.handlers["prompt.submit"] = submit;
    socket.lose();
  };
}

it("a message that landed before the connection dropped shows as sent and runs once", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheAnswer(engine);

  await user.type(messageBox(), "How is Acme doing?{Enter}");
  const run = await engine.nextRun();
  await waitFor(() => expect(sentUnder(engine)).toHaveLength(2));
  await engineDoes(() => run.delta("Acme renews in March."));
  await engineDoes(() => run.complete());

  await waitFor(() =>
    expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]),
  );
  const [submitted, asked] = sentUnder(engine);
  expect(submitted).toMatch(/^prompt\.submit \S+$/);
  expect(asked).toBe(submitted?.replace("prompt.submit", "prompt.status"));
  expect(within(sessionLog()).queryByText(REFUSED)).not.toBeInTheDocument();
});

it("a message that never reached Atlas says it wasn't sent, not that Atlas refused it", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheMessage(engine);

  await user.type(messageBox(), "How is Acme doing?{Enter}");

  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();
  expect(within(sessionLog()).queryByText(REFUSED)).not.toBeInTheDocument();
  expect(sentUnder(engine).map((call) => call.split(" ")[0])).toEqual([
    "prompt.submit",
    "prompt.status",
  ]);
});

it("a message sent again under its first id replaces the failed attempt", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheMessage(engine);
  await user.type(messageBox(), "How is Acme doing?{Enter}");
  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();

  await user.type(messageBox(), "How is Acme doing?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("Acme renews in March."));
  await engineDoes(() => run.complete());

  const [first, , again] = sentUnder(engine);
  expect(again).toBe(first);
  expect(said()).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]);
});

it("the same words after the retry window leave the earlier failure visible", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheMessage(engine);
  await user.type(messageBox(), "How is Acme doing?{Enter}");
  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();

  vi.setSystemTime(Date.now() + KEPT_MS + 1);
  await user.type(messageBox(), "How is Acme doing?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.complete());

  const [first, , again] = sentUnder(engine);
  expect(again).not.toBe(first);
  expect(within(sessionLog()).getAllByText("How is Acme doing?")).toHaveLength(2);
  expect(within(sessionLog()).getByText(NOT_SENT)).toBeVisible();
});

it("each message goes under its own id", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);

  await user.type(messageBox(), "How is Acme doing?{Enter}");
  const first = await engine.nextRun();
  await engineDoes(() => first.complete());
  await user.type(messageBox(), "And Globex?{Enter}");
  await engine.nextRun();

  const [one, two] = sentUnder(engine);
  expect(one).not.toBe(two);
});

it("a correction sent again replaces its unsent copy in the reply", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "How are my deals?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("Acme renews "));
  dropsTheMessage(engine);

  await user.type(messageBox(), "Omit Globex{Enter}");

  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();
  expect(within(sessionLog()).queryByText(REFUSED)).not.toBeInTheDocument();
  expect(run.corrections).toEqual([]);

  await user.type(messageBox(), "{Enter}");
  await waitFor(() => expect(run.corrections).toEqual(["Omit Globex"]));
  expect(within(sessionLog()).getAllByText("Omit Globex")).toHaveLength(1);
  expect(within(sessionLog()).queryByText(NOT_SENT)).not.toBeInTheDocument();
});

it("a correction whose fate Atlas couldn't then say reads as unknown, never as refused", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "How are my deals?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("Acme renews "));
  dropsTheMessage(engine);
  engine.handlers["prompt.status"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });

  await user.type(messageBox(), "Omit Globex{Enter}");
  await waitFor(() => expect(sentUnder(engine)).toHaveLength(3));
  await engineDoes(() => undefined);

  expect(
    within(sessionLog()).getByText(
      "Atlas couldn't say whether it received this message. Temporary read failure.",
    ),
  ).toHaveAttribute("role", "status");
  expect(within(sessionLog()).queryByText(REFUSED)).not.toBeInTheDocument();
});

it("an edit that never reached Atlas puts the conversation back and says it wasn't sent", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [
    ["rep", "How is Acme doing?"],
    ["atlas", "Acme renews in March."],
  ]);
  const { user } = await openSessionPage(engine);
  await user.click(await screen.findByRole("button", { name: "How is Acme doing?" }));
  await waitFor(() => expect(said()).toHaveLength(2));
  dropsTheMessage(engine);

  const message = within(sessionLog()).getByText("How is Acme doing?").closest("article");
  await user.click(within(message as HTMLElement).getByRole("button", { name: "Edit message" }));
  await user.type(screen.getByRole("textbox", { name: "Your message" }), " And Globex?{Enter}");

  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();
  expect(said().slice(0, 2)).toEqual(["youHow is Acme doing?", "atlasAcme renews in March."]);
});

async function sentThenNewChat(engine: FakeEngine, words: string) {
  const { user, messageBox } = await openSessionPage(engine);
  const create = engine.handlers["session.create"];
  const held: (() => void)[] = [];
  engine.handlers["session.create"] = (params, exchange) =>
    void held.push(() => create(params, exchange));
  await user.type(messageBox(), `${words}{Enter}`);
  await waitFor(() => expect(held).toHaveLength(1));
  await user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Start a new chat",
    }),
  );
  await engineDoes(() => held[0]?.());
}

it("a first message whose chat was made after the user left still asks whether it landed", async () => {
  const engine = new FakeEngine();
  dropsTheAnswer(engine);

  await sentThenNewChat(engine, "Compare SQLite and Postgres");

  const run = await engine.nextRun();
  expect(run.prompt).toBe("Compare SQLite and Postgres");
  await waitFor(() => expect(sentUnder(engine)).toHaveLength(2));
  const [submitted, asked] = sentUnder(engine);
  expect(asked).toBe(submitted?.replace("prompt.submit", "prompt.status"));
  expect(screen.queryByText(/It was “Compare SQLite and Postgres”/)).not.toBeInTheDocument();
});

it("a first message refused after the user left says so in a toast, with its words", async () => {
  const engine = new FakeEngine();
  engine.handlers["prompt.submit"] = (_params, { refuse }) =>
    refuse({ code: -32602, message: "No." });

  await sentThenNewChat(engine, "Compare SQLite and Postgres");

  expect(
    await screen.findByText(
      "Atlas couldn't take this message. No. It was “Compare SQLite and Postgres”.",
    ),
  ).toBeInTheDocument();
});

function dropsTheFirstChatAnswer(engine: FakeEngine) {
  const create = engine.handlers["session.create"];
  let dropped = false;
  engine.handlers["session.create"] = (params, exchange) => {
    if (dropped) return create(params, exchange);
    dropped = true;
    create(params, { ...exchange, answer: () => exchange.socket.lose() });
  };
}

const chatKeys = (engine: FakeEngine) =>
  engine.requestKeys.sent.flatMap(({ method, key }) => (method === "session.create" ? [key] : []));

it("a first message whose new chat's answer was lost to the connection goes through once it's back", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheFirstChatAnswer(engine);

  await user.type(messageBox(), "Compare SQLite and Postgres{Enter}");
  await waitFor(() => expect(engine.sockets).toHaveLength(2));
  await engineDoes(() => undefined);
  expect(within(sessionLog()).queryByText(/Waiting to confirm/)).not.toBeInTheDocument();
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("SQLite is one file."));
  await engineDoes(() => run.complete());

  await waitFor(() =>
    expect(said()).toEqual(["youCompare SQLite and Postgres", "atlasSQLite is one file."]),
  );
  const keys = chatKeys(engine);
  expect(keys).toHaveLength(2);
  expect(new Set(keys).size).toBe(1);
});

it("files started from Home whose new chat's answer was lost go into that chat once it's back", async () => {
  const engine = new FakeEngine();
  const { user } = await openSessionPage(engine);
  dropsTheFirstChatAnswer(engine);
  await user.upload(
    await screen.findByLabelText("Files to attach"),
    new File(["x".repeat(1024)], "report.pdf", { type: "application/pdf" }),
  );
  await user.type(screen.getByRole("textbox", { name: "Ask Atlas" }), "Summarise this");

  await user.click(screen.getByRole("button", { name: "Start" }));

  const run = await engine.nextRun();
  expect(run.prompt).toBe("Summarise this");
  expect([...engine.messageFiles.sent.values()].map((f) => [f.name, f.session_id])).toEqual([
    ["report.pdf", run.sessionId],
  ]);
  const keys = chatKeys(engine);
  expect(keys).toHaveLength(2);
  expect(new Set(keys).size).toBe(1);
});

it("a first message whose new chat Atlas didn't answer in time goes through once Atlas answers", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  const create = engine.handlers["session.create"];
  const held: (() => void)[] = [];
  engine.handlers["session.create"] = (params, exchange) =>
    void held.push(() => create(params, exchange));

  await user.type(messageBox(), "Compare SQLite and Postgres{Enter}");
  await wait(31_000);
  await wait(31_000);
  engine.handlers["session.create"] = create;
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));
  const run = await engine.nextRun();
  await engineDoes(() => run.delta("SQLite is one file."));
  await engineDoes(() => run.complete());

  await waitFor(() =>
    expect(said()).toEqual(["youCompare SQLite and Postgres", "atlasSQLite is one file."]),
  );
  expect(engine.sockets).toHaveLength(1);
  const keys = chatKeys(engine);
  expect(keys.length).toBeGreaterThanOrEqual(3);
  expect(new Set(keys).size).toBe(1);
  expect(within(sessionLog()).queryByText(/Waiting to confirm/)).not.toBeInTheDocument();
});

function holdsNewChats(engine: FakeEngine) {
  const create = engine.handlers["session.create"];
  const held: (() => void)[] = [];
  engine.handlers["session.create"] = (params, exchange) =>
    void held.push(() => create(params, exchange));
  return held;
}

const submittedTo = (engine: FakeEngine) =>
  engine.requests.flatMap(({ method, params }) =>
    method === "prompt.submit"
      ? [(params as RpcMethods["prompt.submit"]["params"]).session_id]
      : [],
  );

it("files and a spoken message sent while a new chat opens go into that one chat", async () => {
  const engine = new FakeEngine();
  const { user, compose } = await openSessionPage(engine);
  await user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Start a new chat",
    }),
  );
  const held = holdsNewChats(engine);
  await user.upload(
    await screen.findByLabelText("Files to attach"),
    new File(["x".repeat(1024)], "report.pdf", { type: "application/pdf" }),
  );
  await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Summarise this{Enter}");
  await waitFor(() => expect(held).toHaveLength(1));

  await act(async () => void (await compose.say("And the appendix", {})));
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));

  await waitFor(() => expect(submittedTo(engine)).toHaveLength(2));
  const filedIn = [...engine.messageFiles.sent.values()].map((file) => file.session_id);
  expect(new Set([...filedIn, ...submittedTo(engine)]).size).toBe(1);
  expect(chatKeys(engine)).toHaveLength(1);
});

it("Stop gives up a first message whose new chat Atlas hasn't opened yet", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  const held = holdsNewChats(engine);
  await user.type(messageBox(), "Compare SQLite and Postgres{Enter}");
  await waitFor(() => expect(held).toHaveLength(1));

  await user.click(screen.getByRole("button", { name: "Stop" }));

  expect(
    await within(sessionLog()).findByText("You stopped this before Atlas answered."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Talk live" })).toBeInTheDocument();
  await wait(31_000);
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));
  expect(chatKeys(engine)).toHaveLength(1);
  expect(submittedTo(engine)).toEqual([]);
});

async function filesWaitOnANewChat(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Start a new chat",
    }),
  );
  const held = holdsNewChats(engine);
  await opened.user.upload(
    await screen.findByLabelText("Files to attach"),
    new File(["x".repeat(1024)], "report.pdf", { type: "application/pdf" }),
  );
  await opened.user.type(
    screen.getByRole("textbox", { name: "Message Atlas" }),
    "Summarise this{Enter}",
  );
  await waitFor(() => expect(held).toHaveLength(1));
  return { ...opened, held };
}

it("Stop gives up a first message with files whose new chat Atlas hasn't opened yet", async () => {
  const engine = new FakeEngine();
  const { user, held } = await filesWaitOnANewChat(engine);

  await user.click(screen.getByRole("button", { name: "Stop" }));

  await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));
  await engineDoes(() => undefined);
  expect(submittedTo(engine)).toEqual([]);
  expect(engine.messageFiles.sent.size).toBe(0);
  expect(chatKeys(engine)).toHaveLength(1);
});

it("Stop never sends the box it turns back into Send", async () => {
  const engine = new FakeEngine();
  await filesWaitOnANewChat(engine);

  const pressed = fireEvent.click(screen.getByRole("button", { name: "Stop" }));

  expect(pressed).toBe(false);
});

it("a Stop that gives up files going to a new chat keeps them and the words, with no error", async () => {
  const engine = new FakeEngine();
  const { user } = await filesWaitOnANewChat(engine);

  await user.click(screen.getByRole("button", { name: "Stop" }));

  await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("Summarise this");
  expect(screen.getByText("report.pdf")).toBeVisible();
  expect(screen.queryByText(/Atlas couldn't take those files/)).not.toBeInTheDocument();
  expect(screen.queryByText(/You stopped it/)).not.toBeInTheDocument();
});

it("starting another new chat while files wait on the last one ends the wait, keeping them and the words", async () => {
  const engine = new FakeEngine();
  const { user, held } = await filesWaitOnANewChat(engine);

  await user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Start a new chat",
    }),
  );

  await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  expect(screen.queryByRole("button", { name: "Stop" })).not.toBeInTheDocument();
  await engineDoes(() => held.splice(0).forEach((answer) => answer()));
  await engineDoes(() => undefined);
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("Summarise this");
  expect(screen.getByText("report.pdf")).toBeVisible();
  expect(screen.queryByText(/Atlas couldn't take those files/)).not.toBeInTheDocument();
  expect(submittedTo(engine)).toEqual([]);
  expect(engine.messageFiles.sent.size).toBe(0);
});

it("a stopped new chat never takes another chat's running work as its own", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.tasks.set("elsewhere", {
    steps: [],
    id: "elsewhere",
    session_id: "acme",
    instruction: "Draft the renewal",
    parent_id: null,
    status: "running",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  const { user, messageBox } = await openSessionPage(engine);
  const held = holdsNewChats(engine);
  await user.type(messageBox(), "Compare SQLite and Postgres{Enter}");
  await waitFor(() => expect(held).toHaveLength(1));

  await user.click(screen.getByRole("button", { name: "Stop" }));

  expect(
    await within(sessionLog()).findByText("You stopped this before Atlas answered."),
  ).toBeVisible();
  await wait(1_500);
  expect(screen.getByRole("button", { name: "Talk live" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop" })).not.toBeInTheDocument();
  const sessionless = engine.requests.filter(({ method, params }) => {
    const read = params as RpcMethods["task.list"]["params"];
    return method === "task.list" && !read.session_id && !read.task_id;
  });
  expect(sessionless).toEqual([]);
});
