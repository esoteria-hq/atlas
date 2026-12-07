// A message whose connection dropped before Atlas answered.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { RpcMethods } from "../../src/contract/generated";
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
  engine.handlers["prompt.submit"] = (_params, { socket }) => socket.lose();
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

it("a message that never reached Atlas, sent again, goes under its first id", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);
  dropsTheMessage(engine);
  await user.type(messageBox(), "How is Acme doing?{Enter}");
  expect(await within(sessionLog()).findByText(NOT_SENT)).toBeVisible();

  await user.type(messageBox(), "How is Acme doing?{Enter}");

  await waitFor(() => expect(sentUnder(engine).length).toBeGreaterThanOrEqual(3));
  const [first, , again] = sentUnder(engine);
  expect(again).toBe(first);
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

it("a correction that never reached Atlas says it wasn't sent", async () => {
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
