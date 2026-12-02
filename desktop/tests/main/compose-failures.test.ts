// A press whose run failed says why, with the one key that fixes it (V13, Grok Bot's failed turn
// kinds): Atlas's model off, busy or too slow, else that Atlas couldn't finish it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OPEN_ATLAS } from "../../src/main/compose/capsule-words";
import { composeHarness } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

describe("a press whose run failed", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it.each([
    ["model_off", { kind: "notice", text: "Atlas's model is off.", act: OPEN_ATLAS }],
    ["model_busy", { kind: "notice", text: "Atlas's model is busy. Try again in a moment." }],
    ["too_slow", { kind: "notice", text: "Atlas's model took too long. Try again." }],
    ["other", { kind: "notice", text: "Atlas couldn't finish that." }],
  ] as const)("a run that failed as %s says so", async (reason, view) => {
    const compose = composeHarness();
    await press(compose, "reply yes");
    compose.engine.answer("", "error", { reason });

    expect(compose.capsule.view).toEqual(view);
  });

  it("from an engine that sends no reason says only that Atlas couldn't finish", async () => {
    const compose = composeHarness();
    await press(compose, "reply yes");
    compose.engine.answer("", "error");

    expect(compose.capsule.view).toEqual({ kind: "notice", text: "Atlas couldn't finish that." });
  });
});
