// Compose cancels pending context safely and keeps read-only highlights separate from insertion identity.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { composeHarness } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());
async function press(compose: ReturnType<typeof composeHarness>, words: string) {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

it.each(["screen", "selection"])(
  "Esc while %s context is pending submits nothing",
  async (stage) => {
    const compose = composeHarness();
    let finish: () => void = () => {};
    const { selection: _ignored, ...pageRest } = compose.helper.capture.page ?? {};
    const capture = { ...compose.helper.capture, page: pageRest, targets: { insert: "field" } };
    if (stage === "screen")
      compose.helper.captureScreen = () =>
        new Promise((resolve) => {
          finish = () => resolve(capture);
        });
    else {
      compose.helper.capture = capture;
      compose.helper.captureSelection = () =>
        new Promise((resolve) => {
          finish = () => resolve("The original context.");
        });
    }
    await press(compose, "Use the selected context");
    expect(compose.engine.presses).toEqual([]);
    compose.escape.press();
    finish();
    await settle();
    expect(compose.engine.presses).toEqual([]);
    expect(compose.controller.active).toBe(false);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    if (stage === "screen") expect(compose.rings).toEqual([]);
  },
);

it("canceling during an accepted submission interrupts its late session without staying busy", async () => {
  const compose = composeHarness();
  let finish: () => void = () => {};
  const waiting = new Promise<void>((resolve) => {
    finish = resolve;
  });
  const submit = compose.engine.submit;
  compose.engine.submit = async (text, screen) => {
    const session = await submit(text, screen);
    await waiting;
    return session;
  };
  await press(compose, "Use this context");
  expect(compose.engine.presses).toHaveLength(1);
  compose.escape.press();
  finish();
  await settle();
  expect(compose.engine.interrupted).toEqual(["compose-1"]);
  expect(compose.controller.active).toBe(false);
  expect(compose.capsule.view).toEqual({ kind: "hidden" });
});

it("canceling an answer delivery before the app check finishes inserts nothing", async () => {
  const compose = composeHarness();
  await press(compose, "Rewrite this");
  compose.engine.answer("Canceled answer.");
  let finish: () => void = () => {};
  compose.helper.frontmost = () =>
    new Promise((resolve) => {
      finish = () => resolve({ app: "Google Chrome" });
    });
  compose.tab.press();
  await settle();
  compose.controller.cancel();
  finish();
  await settle();
  expect(compose.helper.inserted).toEqual([]);
  expect(compose.clipboard.written).toEqual([]);
  expect(compose.capsule.view).toEqual({ kind: "hidden" });
});

it("reads a read-only highlight after release without treating its context token as insertion permission", async () => {
  const compose = composeHarness({ platform: "win32" });
  compose.helper.capture = {
    app: "Google Chrome",
    targets: { selection: "read-only-context" },
  };
  let readTarget = "";
  compose.helper.captureSelection = async (target) => {
    readTarget = target;
    return "Highlighted page text.";
  };
  await press(compose, "Rewrite the highlight");
  expect(readTarget).toBe("read-only-context");
  expect(compose.engine.presses[0]?.screen.selection).toBe("Highlighted page text.");
  compose.engine.answer("Rewritten words.");
  expect(compose.tab.armed).toBe(false);
  compose.tab.press();
  await settle();
  expect(compose.helper.inserted).toEqual([]);
  compose.controller.copyPressed();
  await settle();
  expect(compose.clipboard.text).toBe("Rewritten words.");
});

describe("what stays on this computer", () => {
  it("never sends a capture's bundle id or never-look host", async () => {
    const { screenOf } = await import("../../src/main/compose/context");
    const sent = screenOf({
      app: "Firefox",
      bundleId: "org.mozilla.firefox",
      page: { host: "zz.example" },
    });
    expect(JSON.stringify(sent)).not.toMatch(/mozilla|zz\.example/);
  });
});
