// A spoken yes in the pill acts only on the card that same press drafted. The card "what needs
// me?" brings up was not drafted by the press: a spoken yes or dismiss on it decides nothing, the
// card stays as it was and the pill says "This one needs a click."; its yes key, clicked, decides
// it, and a spoken "not now" still sets it aside. A card the press drafted takes a spoken yes as
// before.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, ComposeAppActResult } from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

/** The user holds the Compose key and says `words`, which the engine reads as `verb`. */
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
}

const shown = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;

/** The pill after "what needs me?" brought up `card`, waiting there. */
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

/** A press whose run drafted `card`, then ended. */
async function draftedBy(card: ApprovalCard): Promise<Harness> {
  const compose = composeHarness();
  await say(compose, "email Priya the contract");
  compose.engine.send("approval.request", { card });
  compose.engine.answer("It's waiting for your yes.");
  await settle();
  return compose;
}

const email = () =>
  draftedCard({
    kind: "email.send",
    summary: "Email to priya@acme.com: Contract",
    yes_word: "Send",
  });

describe("a spoken yes in the pill", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("marks the card 'what needs me?' brings up as not asked for, and a drafted card as asked", async () => {
    expect(shown(await broughtUp(email()))).toMatchObject({ asked: false, waiting: true });
    expect(shown(await draftedBy(email()))).toMatchObject({ asked: true, waiting: true });
  });

  it("on a card the press did not draft decides nothing: it needs a click, the card unchanged", async () => {
    const compose = await broughtUp(email());
    const before = shown(compose);
    await say(compose, "send it", "approve");

    expect(compose.engine.decisions).toEqual([]);
    expect(shown(compose)).toEqual({ ...before, outcome: "This one needs a click." });
    expect(compose.capsule.cues.at(-1)).toBe("error");
    // The click right there still decides it.
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a spoken dismiss on that card decides nothing either: it needs a click", async () => {
    const compose = await broughtUp(email());
    const before = shown(compose);
    await say(compose, "dismiss it", "dismiss");

    expect(compose.engine.decisions).toEqual([]);
    expect(shown(compose)).toEqual({ ...before, outcome: "This one needs a click." });
    expect(compose.capsule.cues.at(-1)).toBe("error");
  });

  it("a spoken not now still sets that card aside", async () => {
    const compose = await broughtUp(email());
    await say(compose, "not now", "not_now");
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "spoken" },
    ]);
  });

  it("on the card the press drafted decides it at once, as spoken", async () => {
    const compose = await draftedBy(email());
    await say(compose, "send it", "approve");
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
  });
});
