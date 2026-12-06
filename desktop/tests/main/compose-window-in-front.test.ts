// One surface holds the words when Atlas's window is in front (FIX-SPEC-PILL-2 P-R199, the
// steward's Rule A for the capsule). (a) A waiting card leaves when Atlas's window takes focus: it
// waits in Needs you. (b) An answer alone does not hold the key: with Atlas in front at key-down
// the window takes the words and the answer leaves. (c) Questions keep the key, and while they do
// the window is told, so it prints no say line of its own.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { composeHarness, draftedCard } from "./compose-harness";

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

const questions: AskedQuestion[] = [
  {
    question: "Which day?",
    options: ["Monday", "Tuesday"],
    answer_kind: "choice",
    presentation: "question",
  },
];

describe("Atlas's window in front (P-R199)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("(a) a waiting card leaves, fast and quiet, when Atlas's window takes focus", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    const cues = compose.capsule.cues.length;

    compose.controller.atlasCameForward();

    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
    expect(compose.capsule.cues.length).toBe(cues);
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.cardListening).toBe(0);
    expect(compose.escape.armed).toBe(false);
  });

  it("(a) an answer alone, and nothing at all, stay as they are", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    compose.controller.atlasCameForward();
    expect(compose.capsule.view).toMatchObject({ kind: "answer" });
    const idle = composeHarness();
    idle.controller.atlasCameForward();
    expect(idle.capsule.views).toEqual([]);
  });

  it("(b) with an answer alone, Atlas in front at key-down takes the words, and the answer goes", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Opening Sales.",
      short: "Opening Sales.",
    };
    await press(compose, "open Sales");

    expect(compose.atlasWindow.handed).toEqual(["open Sales"]);
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.capsule.views.filter((view) => view.kind === "answer").at(-1)).toMatchObject({
      text: "Whether Thursday works.",
    });
    expect(compose.capsule.view?.kind).not.toBe("answer");
    // No answer is held under the press: it left at the key.
    const listening = compose.capsule.views.filter((view) => view.kind === "listening").at(-1);
    expect(listening).not.toHaveProperty("under");
  });

  it("(b) over any other app a press while an answer stands follows it up, as built", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    await press(compose, "shorter");
    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.presses).toHaveLength(2);
  });

  it("(b) a waiting card still holds the key with Atlas in front", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    compose.atlasInFront(true);
    await press(compose, "not now");
    expect(compose.atlasWindow.handed).toEqual([]);
  });

  it("(c) questions keep the key; the window is told while they stand", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    compose.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    compose.engine.answer("One thing first.");
    const told = [...compose.atlasWindow.holds];
    compose.atlasInFront(true);
    await press(compose, "Monday");

    expect(told).toEqual([true]);
    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.presses.at(-1)?.instruction).toBe("Monday");
    expect(compose.atlasWindow.holds).toEqual([true, false]);
  });

  it("(c) the window is told the questions left when they close", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    compose.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    compose.engine.answer("One thing first.");
    compose.escape.press();
    expect(compose.atlasWindow.holds).toEqual([true, false]);
  });

  it("(c) never told for a press that starts in Atlas with nothing in the capsule", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    await press(compose, "open Sales");
    compose.atlasInFront(false);
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    expect(compose.atlasWindow.holds).toEqual([]);
  });
});

describe("a card never arrives, or comes back, over Atlas's own window (REVIEW-1-3 F2)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a card drafted while the user switched to Atlas arrives as its line alone", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.atlasInFront(true);
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      line: "Drafted. It's waiting for you in Needs you.",
    });
    expect((compose.capsule.view as { card?: unknown }).card).toBeUndefined();
    expect(compose.engine.cardListening).toBe(0);
    expect(compose.engine.decisions).toEqual([]);
  });

  it("a wordless follow-up over a card closes, fast, once Atlas came forward", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.atlasCameForward();
    compose.escape.press();
    await settle();
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
    expect(compose.engine.decisions).toEqual([]);
    expect(compose.engine.cardListening).toBe(0);
  });

  it("the same, with Atlas in front when the follow-up ends", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.atlasInFront(true);
    compose.escape.press();
    await settle();
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
    expect(compose.engine.decisions).toEqual([]);
  });
});
