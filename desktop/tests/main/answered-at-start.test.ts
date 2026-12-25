// Main answers every call the window can make, once.

import { beforeEach, expect, it, vi } from "vitest";
import { type Edge, invoke, namedChannels, readEdgeFiles } from "../../src/preload/edge";
import { passkeyEdge } from "../../src/preload/edges/passkey";
import { verifyEdge } from "../../src/preload/edges/verify";
import { ONLY_ON_A_VERIFY_RUN } from "../../src/main/verify-run";

vi.mock("electron", () => ({
  app: { isPackaged: false },
  ipcMain: { handle: () => undefined, on: () => undefined },
}));

let main: typeof import("../../src/main/answer");
beforeEach(async () => {
  vi.resetModules();
  main = await import("../../src/main/answer");
});

function answeredAsMainDoes(edge: Edge): void {
  const handlers = Object.fromEntries(
    namedChannels(edge)
      .filter(({ channel }) => channel.kind !== "event")
      .map(({ name }) => [name, () => undefined]),
  );
  // @ts-expect-error -- every edge at once, so no one member's handler types
  main.answer(edge, handlers);
}

const EDGES = readEdgeFiles(import.meta.glob("../../src/preload/edges/*.ts", { eager: true }));

it("main answering every call the window can make is the whole catalog answered", () => {
  EDGES.forEach(answeredAsMainDoes);
  expect(() => main.answeredAll([])).not.toThrow();
});

it("a packaged build tells its fault log instead, for a call nobody may make", () => {
  EDGES.filter((each) => each.name !== passkeyEdge.name).forEach(answeredAsMainDoes);
  const logged: string[] = [];
  main.answeredAll([], (line) => logged.push(line));
  expect(logged).toEqual([expect.stringContaining("window.atlas.passkey.create")]);
});

it("a channel main answers only on a verify run is owed nowhere else", () => {
  EDGES.filter((each) => each.name !== verifyEdge.name).forEach(answeredAsMainDoes);
  main.answer(verifyEdge, { on: () => false });
  expect(() => main.answeredAll([])).toThrow('window.atlas.verify.say ("atlas:verify-say"');
  expect(() => main.answeredAll(ONLY_ON_A_VERIFY_RUN)).not.toThrow();
});

it("the menu bar and the Dock's badge, answered only on a Mac, are owed nowhere else", async () => {
  const { ONLY_ON_A_MAC } = await import("../../src/main/app-menu");
  const mac = ["menu", "dock"];
  EDGES.filter((each) => !mac.includes(each.name)).forEach(answeredAsMainDoes);
  expect(() => main.answeredAll([])).toThrow('window.atlas.dock.setBadge ("dock:badge"');
  expect(() => main.answeredAll(ONLY_ON_A_MAC)).not.toThrow();
});

it("a channel answered twice throws, naming the edge and where each answer came from", () => {
  const twice = invoke<() => Promise<string>>("test:twice");
  const edge = { kind: "edge", name: "thisDevice", part: twice, channels: {} } as const;
  function answerThisDevice() {
    main.answer(edge, { thisDevice: () => "here" });
  }
  function answerItAgain() {
    main.answer(edge, { thisDevice: () => "there" });
  }
  answerThisDevice();
  expect(answerItAgain).toThrow(
    /^window\.atlas\.thisDevice's "test:twice" is answered twice: first from answerThisDevice \(.*answered-at-start\.test\.ts:\d+:\d+\), then from answerItAgain \(.*answered-at-start\.test\.ts:\d+:\d+\)\. Answer it once\.$/,
  );
});
