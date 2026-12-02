// A spoken yes never decides a card the user didn't ask for (FIX-SPEC-PILL P6, the N6 rule the
// window keeps for a card lit by arrival): the card "what needs me?" brings takes a click for its
// yes or dismiss; a spoken "not now" still sets it aside. A card this press drafted is asked for,
// and a spoken yes decides it as before. With the engine's spoken confirm on the card, the yes is
// asked about first ("Send it to Priya?"), and only "yes" sends.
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

/** The capsule after "what needs me?" brought `card`, waiting there. */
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

  it("is marked unasked; this press's own draft is asked", async () => {
    const compose = await broughtUp(email());
    expect(shown(compose)).toMatchObject({ asked: false, waiting: true });
  });

  it("decides nothing on a spoken yes: it needs a click, with the error tone, still waiting", async () => {
    const compose = await broughtUp(email());
    await say(compose, "send it", "approve");

    expect(compose.engine.decisions).toEqual([]);
    expect(shown(compose)).toMatchObject({
      outcome: "This one needs a click.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
    // The click right there decides it.
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("decides nothing on a spoken dismiss either", async () => {
    const compose = await broughtUp(email());
    await say(compose, "dismiss it", "dismiss");
    expect(compose.engine.decisions).toEqual([]);
    expect(shown(compose)).toMatchObject({ outcome: "This one needs a click.", waiting: true });
  });

  it("sets it aside on a spoken not now", async () => {
    const compose = await broughtUp(email());
    await say(compose, "not now", "not_now");
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "spoken" },
    ]);
  });

  // RN4 (merge B2): no confirm opens a way round L5. The engine's spoken confirm on a card the press
  // did not draft changes nothing: a spoken yes is refused, no confirm is asked.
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
