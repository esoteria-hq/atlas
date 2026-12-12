// A request that changes something goes under its intent's request key, so the engine carries it
// out once.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES, type RoutineSaveParams } from "../../src/contract/generated";
import {
  ALREADY_DONE,
  answerOf,
  EngineClient,
  DONE_BEFORE,
  EngineError,
  failureWords,
  STEP_ANSWER_GONE,
  UNSURE,
} from "../../src/shared/engine-client";
import { FIRST_WAIT_MS } from "../../src/shared/redial";
import {
  ASKED_AGAIN_MS,
  KEPT_MS,
  type RequestKey,
  RequestKeys,
} from "../../src/shared/request-keys";
import { FakeEngine } from "./fake-engine";

const ROUTINE: Omit<RoutineSaveParams, "request_key"> = {
  name: "Friday deals",
  instruction: "Every Friday, tell me which deals slipped.",
  trigger: { kind: "schedule", cron: "0 9 * * 5" },
};

let engine: FakeEngine;
let client: EngineClient;

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  engine = new FakeEngine();
  vi.stubGlobal("WebSocket", engine.WebSocket);
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  await opened();
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const opened = async () => {
  await vi.advanceTimersByTimeAsync(FIRST_WAIT_MS);
  await vi.waitFor(() => expect(client.state).toBe("open"));
};
const saves = () => engine.requests.filter(({ method }) => method === "routine.save").length;
const keysOf = (method: string) =>
  engine.requestKeys.sent.filter((sent) => sent.method === method).map(({ key }) => key);

function dropsTheAnswer() {
  const save = engine.handlers["routine.save"];
  engine.handlers["routine.save"] = (params, exchange) => {
    engine.handlers["routine.save"] = save;
    save(params, {
      ...exchange,
      answer: (result) => {
        exchange.answer(result);
        exchange.socket.lose();
      },
    });
  };
}

it("saves a routine once when Save is pressed again after its answer was lost", async () => {
  dropsTheAnswer();
  const lost = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);
  expect(lost).toBeInstanceOf(EngineError);
  await opened();

  const again = answerOf(await client.once("routine.save", ROUTINE));

  expect(again.routine.name).toBe("Friday deals");
  expect(engine.routines.size).toBe(1);
  const [first, second] = keysOf("routine.save");
  expect(second).toBe(first);
});

it("asks whether a lost request landed once connected again, never sending it again", async () => {
  dropsTheAnswer();
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  await opened();

  await vi.waitFor(() =>
    expect(engine.requests.map(({ method }) => method)).toContain("request.status"),
  );
  expect(saves()).toBe(1);
});

it("runs a press once when Atlas never had it, then the dropped connection brings it late", async () => {
  let late: (() => void) | undefined;
  const receive = engine.receive.bind(engine);
  engine.receive = (socket, sent) => {
    if (sent.method !== "routine.save" || late) return receive(socket, sent);
    late = () => receive(socket, sent);
    socket.lose();
  };
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  await opened();
  await vi.waitFor(() =>
    expect(engine.requests.map(({ method }) => method)).toContain("request.status"),
  );
  await new Promise((resolve) => setTimeout(resolve, 0));

  await client.once("routine.save", ROUTINE);
  late?.();

  expect(engine.routines.size).toBe(1);
  const [again, first] = keysOf("routine.save");
  expect(again).toBe(first);
});

it("sends a second press while the first is going under the same key, so it runs once", async () => {
  const [first, second] = await Promise.all([
    client.once("routine.save", ROUTINE),
    client.once("routine.save", ROUTINE),
  ]);

  expect(second).toEqual(first);
  expect(engine.routines.size).toBe(1);
  const [one, two] = keysOf("routine.save");
  expect(two).toBe(one);
});

it("sends without a key to an engine from before request keys, and the action still works", async () => {
  engine.requestKeys.takesKeys = false;

  const saved = answerOf(await client.once("routine.save", ROUTINE));

  expect(saved.routine.name).toBe("Friday deals");
  expect(engine.routines.size).toBe(1);
  expect(keysOf("routine.save")).toEqual([]);
});

it("reads the page again when a lost request turns out to have landed", async () => {
  let readAgain = 0;
  client.onLanded(() => (readAgain += 1));
  dropsTheAnswer();
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  await opened();

  await vi.waitFor(() => expect(readAgain).toBe(1));
  await client.once("routine.save", ROUTINE);
  expect(engine.routines.size).toBe(1);
});

it("lets the key go once a lost request turns out to have been refused", async () => {
  const save = engine.handlers["routine.save"];
  engine.handlers["routine.save"] = (_, exchange) => {
    engine.handlers["routine.save"] = save;
    exchange.refuse({ code: -32602, message: "Atlas couldn't save that routine." });
    exchange.socket.lose();
  };
  const lost = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);
  expect(lost).toEqual(new EngineError(null, "Lost the connection to Atlas."));
  await opened();
  const [lostKey] = keysOf("routine.save");
  await vi.waitFor(() =>
    expect(engine.requests.map((sent) => JSON.stringify(sent))).toContainEqual(
      expect.stringContaining(`"request_key":"${lostKey}"`),
    ),
  );
  await new Promise((resolve) => setTimeout(resolve, 0));

  const saved = answerOf(await client.once("routine.save", ROUTINE));

  expect(saved.routine.name).toBe("Friday deals");
  const [first, second] = keysOf("routine.save");
  expect(second).not.toBe(first);
});

const BROKE = { code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "Atlas hit an internal error." };
const NOT_FINISHED = {
  code: RPC_ERROR_CODES.NOT_FINISHED,
  message:
    "Atlas forgot everything, but couldn't yet wipe the old copies off this computer's disk. Run Forget everything again to finish.",
};

it.each([
  ["broke partway", BROKE],
  ["ended not finished", NOT_FINISHED],
])(
  "keeps Forget everything's key when it %s, so pressing again finishes it",
  async (_, failure) => {
    let readAgain = 0;
    client.onLanded(() => (readAgain += 1));
    const forget = engine.handlers["rep.forget"];
    engine.handlers["rep.forget"] = (_, { refuse }) => {
      engine.handlers["rep.forget"] = forget;
      refuse(failure);
    };
    const broke = await client.once("rep.forget", {}).catch((error: unknown) => error);

    const finished = await client.once("rep.forget", {});

    expect(broke).toEqual(new EngineError(failure.code, failure.message));
    expect(readAgain).toBe(1);
    expect(finished).toMatchObject({ memory: expect.any(Boolean) });
    const [first, second] = keysOf("rep.forget");
    expect(second).toBe(first);
  },
);

it("lets any other request's key go when it broke, so pressing again is a new intent", async () => {
  const save = engine.handlers["routine.save"];
  engine.handlers["routine.save"] = (_, { refuse }) => {
    engine.handlers["routine.save"] = save;
    refuse(BROKE);
  };
  const broke = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);

  const saved = answerOf(await client.once("routine.save", ROUTINE));

  expect(broke).toEqual(new EngineError(BROKE.code, BROKE.message));
  expect(saved.routine.name).toBe("Friday deals");
  const [first, second] = keysOf("routine.save");
  expect(second).not.toBe(first);
});

it("sends the same intent again as a new one once the first was answered", async () => {
  await client.once("routine.save", ROUTINE);
  await client.once("routine.save", ROUTINE);

  const [first, second] = keysOf("routine.save");
  expect(second).not.toBe(first);
  expect(engine.routines.size).toBe(2);
});

it("keeps the key across a Client of another window or a reload", async () => {
  let shared: string | null = null;
  const store = {
    read: () => shared,
    write: (value: string) => void (shared = value),
  };
  client.close();
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    keyStore: store,
  });
  client.start();
  await opened();
  dropsTheAnswer();
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  client.close();

  const reloaded = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    keyStore: store,
  });
  reloaded.start();
  await vi.waitFor(() => expect(reloaded.state).toBe("open"));
  await reloaded.once("routine.save", ROUTINE);
  reloaded.close();

  expect(engine.routines.size).toBe(1);
});

it("turns a switch on again after on (its answer lost) and off", () => {
  const keys = new RequestKeys(null);
  const on = keys.keyFor("text_sends.without_asking", { on: true });
  keys.lost(on);
  const off = keys.keyFor("text_sends.without_asking", { on: false });
  keys.settled(off);

  const again = keys.keyFor("text_sends.without_asking", { on: true });

  expect(again.key.value).not.toBe(on.key.value);
});

it("keeps a lost key for the same intent for ten minutes, then lets it go", () => {
  let now = 0;
  const keys = new RequestKeys(null, () => now);
  const first = keys.keyFor("routine.save", ROUTINE);
  keys.lost(first);

  now += KEPT_MS - 1;
  expect(keys.keyFor("routine.save", ROUTINE).key.value).toBe(first.key.value);
  now += KEPT_MS + 1;
  expect(keys.keyFor("routine.save", ROUTINE).key.value).not.toBe(first.key.value);
});

it("holds a start pressed again from its first press, not its latest", () => {
  let now = 0;
  const keys = new RequestKeys(null, () => now);
  const first = keys.keyFor("ask in background", { text: "x" });
  keys.settled(first, ASKED_AGAIN_MS);

  now += ASKED_AGAIN_MS - 1_000;
  const again = keys.keyFor("ask in background", { text: "x" });
  keys.settled(again, ASKED_AGAIN_MS);
  expect(again.key.value).toBe(first.key.value);

  now += 2_000;
  expect(keys.keyFor("ask in background", { text: "x" }).key.value).not.toBe(first.key.value);
});

function restartsBeforeTheAnswer() {
  const save = engine.handlers["routine.save"];
  engine.handlers["routine.save"] = (params, exchange) => {
    engine.handlers["routine.save"] = save;
    save(params, {
      ...exchange,
      answer: (result) => {
        exchange.answer(result);
        engine.restart();
      },
    });
  };
}

it("answers Save pressed again after a restart as done, keeps its key, and never saves twice", async () => {
  let readAgain = 0;
  client.onLanded(() => (readAgain += 1));
  restartsBeforeTheAnswer();
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  await opened();
  await vi.waitFor(() => expect(readAgain).toBe(1));

  const again = await client.once("routine.save", ROUTINE);
  const third = await client.once("routine.save", ROUTINE);

  expect(again).toBe(ALREADY_DONE);
  expect(third).toBe(ALREADY_DONE);
  expect(engine.routines.size).toBe(1);
  expect(new Set(keysOf("routine.save")).size).toBe(1);
  expect(readAgain).toBe(3);
});

it("fails a command whose step was done before a restart, never answering it done", async () => {
  let wentOn = 0;
  const run = (key: RequestKey) =>
    client.once("routine.save", ROUTINE, { under: key }).then(() => (wentOn += 1));
  restartsBeforeTheAnswer();
  await client.command("save, then go on", {}, run).catch(() => undefined);
  await opened();

  const again = await client.command("save, then go on", {}, run).catch((error: unknown) => error);

  expect(again).not.toBe(ALREADY_DONE);
  expect(again).toEqual(new Error(STEP_ANSWER_GONE));
  expect(wentOn).toBe(0);
  expect(engine.routines.size).toBe(1);
});

it("says a request cut off by a restart may have happened, reads again, and never runs it again", async () => {
  let readAgain = 0;
  client.onLanded(() => (readAgain += 1));
  engine.handlers["routine.save"] = () => engine.restart();
  await client.once("routine.save", ROUTINE).catch(() => undefined);
  await opened();
  await vi.waitFor(() => expect(readAgain).toBe(1));

  const again = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);
  const third = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);

  expect(again).toEqual(new EngineError(RPC_ERROR_CODES.OUTCOME_UNKNOWN, UNSURE));
  expect(third).toEqual(again);
  expect(new Set(keysOf("routine.save")).size).toBe(1);
  expect(engine.routines.size).toBe(0);
});

it("asks again whether the engine takes keys when the first asking failed some other way", async () => {
  const status = engine.handlers["request.status"];
  engine.handlers["request.status"] = (_, { refuse }) => {
    engine.handlers["request.status"] = status;
    refuse({ code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "Atlas is busy." });
  };
  const first = await client.once("routine.save", ROUTINE).catch((error: unknown) => error);

  const saved = answerOf(await client.once("routine.save", ROUTINE));

  expect(first).toEqual(new EngineError(RPC_ERROR_CODES.INTERNAL_ERROR, "Atlas is busy."));
  expect(saved.routine.name).toBe("Friday deals");
  expect(engine.requests.filter(({ method }) => method === "request.status")).toHaveLength(2);
  expect(keysOf("routine.save")).toHaveLength(1);
});

it("says Atlas did it before, or can't say, over any page's own failure words", () => {
  const nothing = "Atlas could not save that. Nothing changed.";
  const done = new EngineError(RPC_ERROR_CODES.ALREADY_ANSWERED, DONE_BEFORE);
  const unsure = new EngineError(RPC_ERROR_CODES.OUTCOME_UNKNOWN, UNSURE);
  const refused = new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "Auto-review holds 50 rules.");

  expect(failureWords(done, nothing)).toBe(DONE_BEFORE);
  expect(failureWords(unsure, nothing)).toBe(UNSURE);
  expect(failureWords(refused, nothing)).toBe(nothing);
  expect(failureWords(refused, nothing, { refusals: true })).toBe("Auto-review holds 50 rules.");
  expect(failureWords(new EngineError(null, "Lost the connection to Atlas."), nothing)).toBe(
    nothing,
  );
});

it("issues request keys and probes through the host's UUID source", async () => {
  client.close();
  let next = 0;
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    randomUUID: () => `host-${++next}`,
  });
  client.start();
  await opened();
  await client.once("routine.save", ROUTINE);
  await client.once("session.create", {}, { fresh: true });
  const status = engine.requests.find((r) => r.method === "request.status");
  expect(status?.params).toEqual({ request_key: expect.stringMatching(/^host-/) });
  expect(keysOf("routine.save")).toEqual([expect.stringMatching(/^host-/)]);
  expect(keysOf("session.create")).toEqual([expect.stringMatching(/^host-/)]);
});
