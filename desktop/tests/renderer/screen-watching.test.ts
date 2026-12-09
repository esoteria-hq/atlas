// The pane's watching line, read back from the engine while Atlas's browser is shown.
import { expect, it } from "vitest";
import type { ComputerUpdatePayload, ScreenStateResult } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";

const READ: ScreenStateResult = {
  computer: null,
  holder: "atlas",
  task_id: null,
  card_waiting: false,
  ask: null,
  browser: "atlas_chrome",
};

function later<T>() {
  let settle: (value: T) => void = () => undefined;
  const promise = new Promise<T>((resolve) => {
    settle = resolve;
  });
  return { promise, settle };
}

async function watching() {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  let connection: (state: string) => void = () => undefined;
  const reads: { params: unknown; answer: (read: Partial<ScreenStateResult>) => void }[] = [];
  const shown = later<{ result: unknown }>();
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: (handler: typeof connection) => {
      connection = handler;
      return () => undefined;
    },
    request: (method: string, params: unknown) => {
      if (method !== "screen.state") return Promise.resolve({ endings: [], computer: null });
      const read = later<ScreenStateResult>();
      reads.push({ params, answer: (answer) => read.settle({ ...READ, ...answer }) });
      return read.promise;
    },
    once: () => shown.promise,
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());
  screen.follow("chat");
  reads.shift()?.answer({});
  await Promise.resolve();
  told({
    session_id: "chat",
    payload: {
      state: "ready",
      text: "",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
      browser: "atlas_chrome",
      task_id: "pane-task",
    },
  });
  const showing = screen.showBrowser();
  return { screen, reads, shown, showing, reconnected: () => connection("open") };
}

const settled = async () => {
  for (let i = 0; i < 5; i++) await Promise.resolve();
};

it("a Screen read begun while Show waited, answered after it, leaves the pane watching", async () => {
  const { screen, reads, shown, showing, reconnected } = await watching();
  reconnected();
  const before = reads.at(-1);

  shown.settle({ result: { holder: "atlas", message_id: null, continuation: "not_requested" } });
  await showing;
  expect(screen.$screen.get().watching).toBe(true);
  before?.answer({});
  await settled();

  expect(screen.$screen.get().watching).toBe(true);
  screen.stop();
});

it("reads the Screen of the task Show showed, not whichever the chat selects now", async () => {
  const { screen, reads, shown, showing, reconnected } = await watching();
  shown.settle({ result: { holder: "atlas", message_id: null, continuation: "not_requested" } });
  await showing;

  reconnected();

  expect(reads.at(-1)?.params).toEqual({ session_id: "chat", task_id: "pane-task" });
  screen.stop();
});

it("a chat left while its browser opened says Opening again on coming back, then watching once Show answers", async () => {
  const { screen, reads, shown, showing } = await watching();
  screen.follow("another chat");
  for (const read of reads.splice(0)) read.answer({});
  await settled();

  screen.follow("chat");
  expect(screen.$screen.get().opening).toBe(true);
  for (const read of reads.splice(0)) read.answer({});
  await settled();
  expect(screen.$screen.get().opening).toBe(true);

  shown.settle({ result: { holder: "atlas", message_id: null, continuation: "not_requested" } });
  await showing;

  expect(screen.$screen.get()).toMatchObject({ opening: false, watching: true });
  screen.stop();
});

it("a computer.update for another task while Take over or Hand back waits does not drop the control result", async () => {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  const controlCalls: { method: string; answer: (result: unknown) => void }[] = [];
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: () => () => undefined,
    request: (method: string) =>
      Promise.resolve(method === "screen.state" ? READ : { endings: [], computer: null }),
    once: (method: string) => {
      const deferred = later<{ result: unknown }>();
      controlCalls.push({ method, answer: (result) => deferred.settle({ result }) });
      return deferred.promise;
    },
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());
  screen.follow("chat");
  await settled();
  told({
    session_id: "chat",
    payload: {
      state: "ready",
      text: "",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
      browser: "atlas_chrome",
      task_id: "task-1",
    },
  });

  const taking = screen.takeOver();
  expect(screen.$screen.get().pending).toBe("takeOver");
  told({
    session_id: "chat",
    payload: {
      state: "ready",
      text: "",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
      browser: "atlas_chrome",
      task_id: "task-2",
    },
  });
  controlCalls.shift()?.answer({ holder: "rep", task_id: "task-1" });
  await taking;
  expect(screen.$screen.get()).toMatchObject({ holder: "user", pending: null });

  const handing = screen.handBack();
  expect(screen.$screen.get().pending).toBe("handBack");
  told({
    session_id: "chat",
    payload: {
      state: "ready",
      text: "",
      route: "cloud",
      held_by: "user",
      lifecycle: "ready",
      browser: "atlas_chrome",
      task_id: "task-3",
    },
  });
  controlCalls.shift()?.answer({ holder: "atlas", continuation: "not_requested" });
  await handing;
  expect(screen.$screen.get()).toMatchObject({ holder: "atlas", pending: null });
  screen.stop();
});

it("a Screen read begun before Take over, answered after it, cannot snap holder or watching back", async () => {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  let connection: (state: string) => void = () => undefined;
  const reads: { answer: (read: Partial<ScreenStateResult>) => void }[] = [];
  const calls: { answer: (result: unknown) => void }[] = [];
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: (handler: typeof connection) => {
      connection = handler;
      return () => undefined;
    },
    request: (method: string) => {
      if (method !== "screen.state") return Promise.resolve({ endings: [], computer: null });
      const read = later<ScreenStateResult>();
      reads.push({ answer: (answer) => read.settle({ ...READ, ...answer }) });
      return read.promise;
    },
    once: () => {
      const deferred = later<{ result: unknown }>();
      calls.push({ answer: (result) => deferred.settle({ result }) });
      return deferred.promise;
    },
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());
  screen.follow("chat");
  reads.shift()?.answer({});
  await settled();
  told({
    session_id: "chat",
    payload: {
      state: "ready",
      text: "",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
      browser: "atlas_chrome",
      task_id: "pane-task",
    },
  });
  const showing = screen.showBrowser();
  calls.shift()?.answer({ holder: "atlas", message_id: null, continuation: "not_requested" });
  await showing;
  expect(screen.$screen.get().watching).toBe(true);

  connection("open");
  const staleRead = reads.at(-1);
  const taking = screen.takeOver();
  calls.shift()?.answer({ holder: "rep", task_id: "pane-task" });
  await taking;
  expect(screen.$screen.get()).toMatchObject({ holder: "user", watching: false, inWindow: true });

  staleRead?.answer({ holder: "atlas", shown: true });
  await settled();

  expect(screen.$screen.get()).toMatchObject({ holder: "user", watching: false, inWindow: true });
  screen.stop();
});
