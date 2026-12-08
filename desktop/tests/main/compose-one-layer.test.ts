// Escape closes one layer, and a press that says nothing loses nothing.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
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

const STANDING = {
  answer: async (compose: Harness) => {
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
  },
  card: async (compose: Harness) => {
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
  },
  questions: async (compose: Harness) => {
    await press(compose, "reply to Priya");
    compose.engine.send("questions.asked", { tool_call_id: "ask-1", questions });
    compose.engine.answer("One thing first.");
  },
} as const;

const WORDLESS = {
  "key down then Esc": async (compose: Harness) => {
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.escape.press();
    await settle();
  },
  "key down then a spoiled press": async (compose: Harness) => {
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "abandon" });
    await settle();
  },
  "a latch then four silent seconds": async (compose: Harness) => {
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: true });
    compose.controller.micEvent({ takeId: "press-1", kind: "live" });
    await vi.advanceTimersByTimeAsync(4_000);
  },
  "nothing heard": async (compose: Harness) => {
    compose.voice.final = async () => "";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
  },
} as const;

const sameAs = (before: CapsuleView | undefined): Record<string, unknown> => {
  if (before?.kind === "answer")
    return before.card
      ? { kind: "answer", card: { id: before.card.id, waiting: true } }
      : { kind: "answer", text: before.text, insertable: false };
  if (before?.kind === "questions") return { kind: "questions", lead: before.lead };
  throw new Error(`nothing stood: ${before?.kind}`);
};

describe("a follow-up press that says nothing brings back what stood", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  for (const [standing, standUp] of Object.entries(STANDING))
    for (const [how, endWordless] of Object.entries(WORDLESS))
      it(`${standing}: ${how}`, async () => {
        const compose = composeHarness();
        await standUp(compose);
        const before = compose.capsule.view;
        const shownBefore = compose.capsule.views.length;
        await endWordless(compose);

        expect(compose.capsule.view).toMatchObject(sameAs(before));
        const between = compose.capsule.views.slice(shownBefore, -1);
        expect(between.filter((view) => view.kind === "notice")).toEqual([]);
        expect(between.filter((view) => view.kind === "hidden")).toEqual([]);
        expect(compose.engine.decisions).toEqual([]);
        expect(compose.escape.armed).toBe(true);
        expect(compose.tab.armed).toBe(false);
        if (how !== "key down then a spoiled press")
          expect(compose.capsule.cues.at(-1)).toBe("cancel");
        if (standing === "card") {
          compose.controller.decidePressed("card-1", "approve");
          await settle();
          expect(compose.engine.decisions).toEqual([
            { card: "card-1", decision: "approve", by: "pressed" },
          ]);
          return;
        }
        compose.escape.press();
        expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
      });

  it("an answer comes back with at least 20 s on its clock", async () => {
    const compose = composeHarness();
    await STANDING.answer(compose);
    await vi.advanceTimersByTimeAsync(7_000);
    await WORDLESS["key down then Esc"](compose);
    await vi.advanceTimersByTimeAsync(19_900);
    expect(compose.capsule.view?.kind).toBe("answer");
    await vi.advanceTimersByTimeAsync(200);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("a card comes back with its 60 s afresh", async () => {
    const compose = composeHarness();
    await STANDING.card(compose);
    await vi.advanceTimersByTimeAsync(50_000);
    await WORDLESS["key down then Esc"](compose);
    await vi.advanceTimersByTimeAsync(59_900);
    expect(compose.capsule.view?.kind).toBe("answer");
    await vi.advanceTimersByTimeAsync(200);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("questions come back with their clock as it was", async () => {
    const compose = composeHarness();
    await STANDING.questions(compose);
    await vi.advanceTimersByTimeAsync(4 * 60_000);
    await WORDLESS["key down then Esc"](compose);
    await vi.advanceTimersByTimeAsync(60_000 - 100);
    expect(compose.capsule.view?.kind).toBe("questions");
    await vi.advanceTimersByTimeAsync(200);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("questions being read come back with their clock still stopped", async () => {
    const compose = composeHarness();
    await STANDING.questions(compose);
    compose.controller.readingPressed(true);
    await WORDLESS["key down then Esc"](compose);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(compose.capsule.view?.kind).toBe("questions");
  });

  it("says how to speak only when nothing stood", async () => {
    const alone = composeHarness({ teach: true });
    await WORDLESS["a latch then four silent seconds"](alone);
    const over = composeHarness({ teach: true });
    await STANDING.answer(over);
    await WORDLESS["a latch then four silent seconds"](over);

    expect(alone.capsule.view).toMatchObject({ kind: "notice", text: "and speak" });
    expect(over.capsule.views.filter((view) => view.kind === "notice")).toEqual([]);
  });

  it("words said to the follow-up still follow it up", async () => {
    const compose = composeHarness();
    await STANDING.answer(compose);
    await press(compose, "shorter");
    expect(compose.engine.presses.map((p) => p.instruction)).toEqual([
      "reply saying Thursday works",
      "shorter",
    ]);
  });
});

describe("a refusal with no key to fix it brings back what stood", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("refused at key-down with nothing to fix: the answer comes back saying why, with the error tone", async () => {
    const compose = composeHarness();
    await STANDING.answer(compose);
    compose.refuse("Atlas can't be reached.");
    compose.controller.handle({ kind: "prepare" });
    await settle();
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Thursday works for me.",
      line: "Atlas can't be reached.",
      insertable: false,
    });
    expect(compose.capsule.views.filter((v) => v.kind === "notice")).toEqual([]);
    expect(compose.capsule.cues.at(-1)).toBe("error");
    expect(compose.escape.armed).toBe(true);
  });

  it("speech down mid-press: the card comes back still waiting, saying so", async () => {
    const compose = composeHarness();
    await STANDING.card(compose);
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.voice.handlers?.onFailure("stt_unavailable");
    await settle();
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      line: "Speech is down. Try again in a moment.",
      card: { waiting: true },
    });
    expect(compose.engine.decisions).toEqual([]);
  });

  it("a silent microphone says so with its key, and what stood goes", async () => {
    const compose = composeHarness();
    await STANDING.answer(compose);
    compose.voice.final = async () => "";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.micEvent({ takeId: "press-1", kind: "live" });
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.micEvent({ takeId: "press-1", kind: "audio", pcm: new ArrayBuffer(640) });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.capsule.view).toMatchObject({
      kind: "notice",
      text: "Your microphone is silent.",
      act: { does: "sound-settings" },
    });
    await vi.advanceTimersByTimeAsync(30_000);
    expect(compose.capsule.views.filter((v) => v.kind === "answer").length).toBe(1);
  });

  it("a microphone lost mid-press says so with no key, over what stood", async () => {
    const compose = composeHarness();
    await STANDING.card(compose);
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.micEvent({ takeId: "press-1", kind: "failed", reason: "track_ended" });
    await settle();

    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      line: "Your microphone stopped. Reconnect it.",
      card: { waiting: true },
    });
  });

  it("a microphone refused mid-press shows its key, and what stood goes", async () => {
    const compose = composeHarness();
    await STANDING.card(compose);
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.micEvent({ takeId: "press-1", kind: "failed", reason: "not_allowed" });
    await settle();

    expect(compose.capsule.view).toMatchObject({
      kind: "notice",
      text: "Atlas needs the microphone.",
      act: { does: "mic-settings" },
    });
  });

  it("a refusal with a key to fix it shows as built, and what stood goes", async () => {
    const compose = composeHarness();
    await STANDING.answer(compose);
    compose.refuse("Atlas is signed out.", { label: "Open Atlas", does: "open-atlas" });
    compose.controller.handle({ kind: "prepare" });
    await settle();
    expect(compose.capsule.view).toMatchObject({ kind: "notice", text: "Atlas is signed out." });
    await vi.advanceTimersByTimeAsync(30_000);
    expect(compose.capsule.views.filter((v) => v.kind === "answer").length).toBe(1);
  });
});
