// A spoken yes never decides a card the user didn't ask for.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, ComposeAppActResult } from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function say(compose: Harness, words: string, verb?: ComposeAppActResult["verb"]) {
  if (verb)
    compose.engine.reading = {
      verb,
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
  return compose.controller;
}

const shown = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;

async function broughtUp(card: ApprovalCard): Promise<Harness> {
  const compose = composeHarness();
  compose.engine.standing.set(card.id, card);
  compose.setNeeds({
    ringing: [],
    quiet: [],
    count: 1,
    now: 1,
    items: [
      {
        key: `card:${card.id}`,
        kind: "yes",
        now: true,
        title: card.summary,
        cardId: card.id,
        contentRevision: 1,
        yesWord: card.yes_word,
        open: { card: card.id },
      },
    ],
  });
  await say(compose, "What needs me?");
  return compose;
}

const email = (changes: Partial<ApprovalCard> = {}) =>
  draftedCard({
    kind: "email.send",
    summary: "Email to priya@acme.com: Contract",
    yes_word: "Send",
    ...changes,
  });

describe("a card the user didn't ask for, in the capsule", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("refuses a spoken yes even when the engine's card carries its spoken confirm", async () => {
    const card = email({
      spoken_confirm: { question: "Send it to Priya?", wait_ms: 30_000 },
    } as Partial<ApprovalCard>);
    const compose = await broughtUp(card);

    await say(compose, "send it", "approve");
    expect(shown(compose)?.confirm).toBeUndefined();
    expect(shown(compose)?.outcome).toBe("This one needs a click.");
    await say(compose, "yes", "approve");
    expect(compose.engine.decisions).toEqual([]);
  });
});
