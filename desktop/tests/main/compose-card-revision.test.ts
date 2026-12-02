// A spoken word acts on the card as it read when the key went down (FIX-SPEC-PILL-2 P-R205). The
// capsule fixes which card at key-down; this pins what it said: a card reworded while the key was
// down is not decided by the word said to it. It waits as it now reads, with the error tone and
// the window's own line for it (F1). "Not now" is exempt: it sets aside whatever the card reads.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ComposeAppActResult } from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
import { CARD_CHANGED } from "../../src/shared/heard-words";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

const reading = (verb: ComposeAppActResult["verb"]): ComposeAppActResult => ({
  verb,
  phrase_ids: [],
  words: null,
  amount: null,
  currency: null,
  book: null,
});

async function drafted(): Promise<Harness> {
  const compose = composeHarness();
  compose.voice.final = async () => "invite Priya for Thursday at 3";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
  compose.engine.send("approval.request", { card: draftedCard({ content_revision: 1 }) });
  compose.engine.answer("It's waiting for your approval.");
  return compose;
}

/** A press over the card whose words arrive after `meanwhile` happened with the key down. */
async function sayOver(
  compose: Harness,
  words: string,
  verb: ComposeAppActResult["verb"],
  meanwhile: () => void = () => undefined,
) {
  compose.engine.reading = reading(verb);
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  meanwhile();
  compose.controller.handle({ kind: "finish" });
  await settle();
}

const reword = (compose: Harness) => () =>
  compose.engine.send("approval.update", {
    card: draftedCard({ content_revision: 2, summary: "Invite priya@acme.com: Friday 9am" }),
  });

const card = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;

describe("a word acts on the card as it read at key-down (P-R205)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a yes said to a card reworded while the key was down decides nothing", async () => {
    const compose = await drafted();
    await sayOver(compose, "book it", "approve", reword(compose));

    expect(compose.engine.decisions).toEqual([]);
    expect(card(compose)).toMatchObject({
      summary: "Invite priya@acme.com: Friday 9am",
      waiting: true,
      outcome: CARD_CHANGED,
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
  });

  it("said again on a fresh press, it sends with the new revision", async () => {
    const compose = await drafted();
    await sayOver(compose, "book it", "approve", reword(compose));
    await sayOver(compose, "book it", "approve");

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
    expect(compose.engine.decidedRevisions).toEqual([2]);
  });

  it("a dismiss is held to the same rule", async () => {
    const compose = await drafted();
    await sayOver(compose, "dismiss it", "dismiss", reword(compose));
    expect(compose.engine.decisions).toEqual([]);
  });

  it("not now is exempt: it sets aside whatever the card reads", async () => {
    const compose = await drafted();
    await sayOver(compose, "not now", "not_now", reword(compose));
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "spoken" },
    ]);
  });

  it("an unchanged card is decided by the word as before", async () => {
    const compose = await drafted();
    await sayOver(compose, "book it", "approve");
    expect(compose.engine.decidedRevisions).toEqual([1]);
  });
});
