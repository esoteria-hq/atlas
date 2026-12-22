// A chat's turn as the engine says it (`turn.state`).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSocket } from "./fake-socket";
import { sayTurn } from "./fake-turn-states";
import { engineDoes, openFromRail, openSessionPage, sessionLog, wait } from "./open-session";

const button = (name: string) => screen.queryByRole("button", { name });
const working = () => within(sessionLog()).queryByRole("status", { name: /^Atlas / });
const reconnected = (engine: FakeEngine) =>
  waitFor(() => {
    expect(engine.sockets.at(-1)?.readyState).toBe(FakeSocket.OPEN);
    expect(screen.queryByRole("status", { name: "Reconnecting" })).not.toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Connecting" })).not.toBeInTheDocument();
  });

async function atWork(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "When does Acme renew?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }));
  return { ...opened, run };
}

describe("a chat's turn state", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("a refused Stop gives the Stop key back, with a toast, while the turn still works", async () => {
    const engine = new FakeEngine();
    const { user, run } = await atWork(engine);
    let refuse = () => {};
    engine.handlers["session.interrupt"] = (_params, exchange) => {
      refuse = () =>
        exchange.refuse({ code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "Couldn't stop it." });
    };

    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(button("Stopping")).toBeDisabled();
    await engineDoes(() => refuse());

    await waitFor(() => expect(button("Stop")).toBeEnabled());
    expect(button("Stopping")).not.toBeInTheDocument();
    expect(await screen.findByText("Atlas couldn't stop this work. Try again.")).toBeVisible();
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }));
    expect(button("Stop")).toBeEnabled();
  });

  it("a Stop the engine took shows Stopping until the engine says the turn ended", async () => {
    const engine = new FakeEngine();
    const { user, run } = await atWork(engine);
    engine.handlers["session.interrupt"] = (_params, { answer }) => {
      answer({ status: "interrupted" });
      sayTurn(engine, run.sessionId, { state: "stopping" });
    };

    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(button("Stopping")).toBeDisabled());

    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "idle", ended: "stopped" }));
    expect(button("Stopping")).not.toBeInTheDocument();
    expect(button("Stop")).not.toBeInTheDocument();
    expect(button("Talk live")).toBeInTheDocument();
  });

  it("the page's orb is at work while a chat is, on any page, and rests after", async () => {
    const engine = new FakeEngine();
    const { run } = await atWork(engine);
    expect(button("Atlas, at work")).toBeInTheDocument();

    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "idle", ended: "answered" }));

    expect(button("Atlas, at work")).not.toBeInTheDocument();
    expect(button("Atlas, ready")).toBeInTheDocument();
  });

  it("a turn waiting on a card shows waiting: no moving orb and no Stop key", async () => {
    const engine = new FakeEngine();
    const { run } = await atWork(engine);
    expect(working()).toBeInTheDocument();
    expect(button("Stop")).toBeInTheDocument();

    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "waiting", on: "card" }));

    expect(working()).not.toBeInTheDocument();
    expect(button("Stop")).not.toBeInTheDocument();
    expect(button("Talk live")).toBeInTheDocument();
  });

  it("a chat opened again shows the turn the engine says: at work between its runs", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "Research Acme's buyers"],
      ["atlas", "Two helpers are on it."],
    ]);
    await openSessionPage(engine);
    await openFromRail("Research Acme's buyers");
    expect(button("Stop")).not.toBeInTheDocument();

    await engineDoes(() => sayTurn(engine, "acme", { state: "working" }));

    expect(button("Stop")).toBeInTheDocument();
    expect(working()).toBeInTheDocument();
  });

  it("after a reconnect the turn is as the engine says afresh", async () => {
    const engine = new FakeEngine();
    const { run } = await atWork(engine);

    await engineDoes(() => engine.drop());
    await reconnected(engine);
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "waiting", on: "answer" }));

    expect(button("Stop")).not.toBeInTheDocument();
    expect(working()).not.toBeInTheDocument();
  });

  it("a turn at work the engine goes quiet about drops back to idle once it isn't fresh", async () => {
    const engine = new FakeEngine();
    const { run } = await atWork(engine);
    vi.useFakeTimers();
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }, 90));

    await wait(89_000);
    expect(button("Stop")).toBeInTheDocument();
    await wait(1_000);

    expect(button("Stop")).not.toBeInTheDocument();
    expect(button("Talk live")).toBeInTheDocument();
    expect(working()).not.toBeInTheDocument();
  });

  it("a turn the engine says again stays at work past its first window", async () => {
    const engine = new FakeEngine();
    const { run } = await atWork(engine);
    vi.useFakeTimers();
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }, 90));

    await wait(60_000);
    await engineDoes(() => sayTurn(engine, run.sessionId, { state: "working" }, 90));
    await wait(60_000);

    expect(button("Stop")).toBeInTheDocument();
  });
});
