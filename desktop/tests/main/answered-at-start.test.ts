// Main answers every call the window can make, once: a second answer for a channel throws naming
// both callers, and once main has started, a call no answer() took fails naming its member, its
// edge and the main module that edge's file says answers it (main/answer.ts, answeredAll).
import { existsSync, readFileSync } from "node:fs";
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

/** Answers every channel `edge` declares for main, as its own answerX() would. */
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

it("a feature whose answers main never makes is named once main has started", () => {
  EDGES.filter((each) => each.name !== passkeyEdge.name).forEach(answeredAsMainDoes);
  expect(() => main.answeredAll([])).toThrow(
    "[main] window.atlas asks main for what nothing answers:\n" +
      'window.atlas.passkey.create ("atlas:passkey-create", an invoke) has no answer in main: call answer(passkeyEdge, { create: … }) in the main module preload/edges/passkey.ts names (main/passkey.ts), from main\'s start (main/index.ts).\n' +
      'window.atlas.passkey.sign ("atlas:passkey-sign", an invoke) has no answer in main: call answer(passkeyEdge, { sign: … }) in the main module preload/edges/passkey.ts names (main/passkey.ts), from main\'s start (main/index.ts).',
  );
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

it("every edge file main answers names, in its first lines, main modules that are there", () => {
  const sources: Record<string, string> = import.meta.glob("../../src/preload/edges/*.ts", {
    query: "?raw",
    import: "default",
    eager: true,
  });
  const files = import.meta.glob("../../src/preload/edges/*.ts", { eager: true });
  const unnamed = Object.entries(files).flatMap(([path, module]) => {
    const answered = readEdgeFiles({ [path]: module })
      .flatMap(namedChannels)
      .some(({ channel }) => channel.kind !== "event");
    const named = main.answeringModules(sources[path] ?? "");
    const file = `preload/edges/${path.split("/").pop() ?? ""}`;
    if (answered && named.length === 0)
      return [
        `${file} names no main module in its first lines: say "Main answers in main/<module>.ts".`,
      ];
    return named
      .filter((module) => !existsSync(new URL(`../../src/${module}`, import.meta.url)))
      .map(
        (module) => `${file} names ${module}, which isn't there: name the module that answers it.`,
      );
  });
  expect(unnamed).toEqual([]);
});

it("main answers signing in before it starts what may throw, as it did before the edges", () => {
  const start = readFileSync(new URL("../../src/main/index.ts", import.meta.url), "utf8");
  const at = (call: string) => start.indexOf(`${call}(`);
  const after = ["createMainWindow", "startUpdates", "startKeys", "startGlances"].filter(
    (call) => at(call) < at("answerSignIn"),
  );
  expect(after, "a throw in these leaves the sign-in channels unanswered").toEqual([]);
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
