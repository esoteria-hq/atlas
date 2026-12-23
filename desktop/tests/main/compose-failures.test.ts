// A press whose run failed says why, with the one key that fixes it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OPEN_ATLAS, OPEN_MODEL } from "../../src/main/compose/capsule-words";
import { composeHarness, draftedCard } from "./compose-harness";
import { drafted } from "./compose-card-press";
import { NOTICES } from "../../src/main/listening";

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
      "Atlas has no AI to run on yet. Choose a subscription or add a key in Settings › Language.",
    ],
    [
      "a subscription that can't run",
      { use: "claude-subscription", plan: null },
      "Atlas can't use your Claude subscription: Claude Code isn't signed in.",
    ],
    [
      "the Own-key plan",
      { use: "needs-key", plan: "own-key" },
      "Atlas needs your AI key. Add it in Settings › Language.",
    ],
  ] as const)(
    "a run held on the user's AI with %s says what Settings › Language offers, and opens it",
    async (_, use, text) => {
      const compose = composeHarness();
      compose.engine.modelUse = use;
      await press(compose, "reply yes");
      compose.engine.answer("", "error", {
        reason: "your_key",
        error:
          "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to sign in, or choose another in Settings › Language.",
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

describe("Compose requires the final transcript", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  async function rejected(compose: Harness, partial: string, code = "stt_unavailable") {
    // A rejected stop can precede the socket's failure callback.
    compose.voice.final = () => Promise.reject(new Error(code));
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.voice.handlers?.onPartial(partial);
    compose.controller.handle({ kind: "finish" });
    await settle();
  }

  it.each([false, true])(
    "doesn't dispatch unfinished words with Atlas in front = %s",
    async (front) => {
      const compose = composeHarness();
      compose.atlasInFront(front);
      await rejected(compose, "Click Dark theme");
      expect(compose.engine.presses).toEqual([]);
      expect(compose.atlasWindow.handed).toEqual([]);
      expect(compose.capsule.view).toEqual({ kind: "notice", text: NOTICES.speechDown });
      expect(compose.controller.active).toBe(false);

      compose.atlasInFront(false);
      await press(compose, "Which theme is selected?");
      expect(compose.engine.presses.map(({ instruction }) => instruction)).toEqual([
        "Which theme is selected?",
      ]);
    },
  );

  it("never reads or decides a waiting control grant from a partial yes", async () => {
    const card = draftedCard({ kind: "mac_app.use", yes_word: "Allow" });
    const compose = await drafted([card]);
    compose.engine.reading = { ...compose.engine.reading, verb: "approve" };
    await rejected(compose, "Allow");
    expect(compose.engine.appActs).toEqual([]);
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      card: { id: card.id, waiting: true },
    });
  });

  it("keeps the speech settings remedy on a refused key even after hearing words", async () => {
    const compose = composeHarness();
    await rejected(compose, "Open Notes", "stt_key_refused");
    expect(compose.engine.presses).toEqual([]);
    expect(compose.capsule.view).toMatchObject({
      kind: "notice",
      text: NOTICES.speechKeyRefused,
      act: { does: "speech-settings" },
    });
  });
});
