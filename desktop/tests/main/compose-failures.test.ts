// A press whose run failed says why, with the one key that fixes it (V13):
// Atlas's model off, busy or too slow, else that Atlas couldn't finish it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OPEN_ATLAS, OPEN_MODEL } from "../../src/main/compose/capsule-words";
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

  it.each([
    [
      "no AI chosen on a self-hosted Atlas",
      { use: "needs-key", plan: null },
      "Atlas has no AI to run on yet. Choose a subscription or add a key in Settings › Model.",
    ],
    [
      "a subscription that can't run",
      { use: "claude-subscription", plan: null },
      "Atlas can't use your Claude subscription: Claude Code isn't signed in.",
    ],
    [
      "the Own-key plan",
      { use: "needs-key", plan: "own-key" },
      "Atlas needs your AI key. Add it in Settings › Model.",
    ],
  ] as const)(
    "a run held on the user's AI with %s says what Settings › Model offers, and opens it",
    async (_, use, text) => {
      const compose = composeHarness();
      compose.engine.modelUse = use;
      await press(compose, "reply yes");
      compose.engine.answer("", "error", {
        reason: "your_key",
        error:
          "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Model.",
      });
      await settle();

      expect(compose.capsule.view).toEqual({ kind: "notice", text, act: OPEN_MODEL });
    },
  );

  it("from an engine that sends no reason says only that Atlas couldn't finish", async () => {
    const compose = composeHarness();
    await press(compose, "reply yes");
    compose.engine.answer("", "error");

    expect(compose.capsule.view).toEqual({ kind: "notice", text: "Atlas couldn't finish that." });
  });
});
