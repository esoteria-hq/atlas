// The first-three confirm, as built now (FIX-SPEC-PILL-2 P-R204): drawn from the engine's
// `spoken_confirm` (V7's shape, `{ question, wait_ms }`), on a drafted card only. A click is the
// yes at once, and never waits; Not now sets aside; it never shows on a click-only or an unasked
// card. The count is the engine's; nothing here counts.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  type ApprovalCard,
  type ComposeAppActResult,
  RPC_ERROR_CODES,
} from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

const confirmable = (changes: Partial<ApprovalCard> = {}) =>
  ({
    ...draftedCard(changes),
    spoken_confirm: { question: "Book it with Priya?", wait_ms: 30_000 },
  }) as ApprovalCard;

async function drafted(card: ApprovalCard): Promise<Harness> {
  const compose = composeHarness();
  compose.voice.final = async () => "invite Priya for Thursday";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
  compose.engine.send("approval.request", { card });
  compose.engine.answer("It's waiting for your approval.");
  return compose;
}

async function sayYes(compose: Harness) {
  compose.engine.reading = {
    verb: "approve",
    phrase_ids: [],
    words: null,
    amount: null,
    currency: null,
    book: null,
  } as ComposeAppActResult;
  compose.voice.final = async () => "book it";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

const card = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;

describe("the confirm (P-R204)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a click on the main key during the question decides once, at once", async () => {
    const compose = await drafted(confirmable());
    await sayYes(compose);
    expect(card(compose)?.confirm).toBeDefined();
    compose.controller.decidePressed("card-1", "approve");
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a click on Not now during the question sets the card aside", async () => {
    const compose = await drafted(confirmable());
    await sayYes(compose);
    compose.controller.decidePressed("card-1", "not_now");
    await settle();
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "pressed" },
    ]);
  });

  it("Esc leaves the question for the waiting card, one layer", async () => {
    const compose = await drafted(confirmable());
    await sayYes(compose);
    compose.escape.press();
    expect(card(compose)).toMatchObject({ waiting: true });
    expect(card(compose)?.confirm).toBeUndefined();
    expect(compose.capsule.view?.kind).toBe("answer");
  });

  it("never shows on a click-only card, even carrying the field", async () => {
    const compose = await drafted(confirmable({ click_only: true }));
    await sayYes(compose);
    expect(card(compose)?.confirm).toBeUndefined();
    expect(compose.engine.decisions).toEqual([]);
  });
});

describe("the engine refusing a spoken decide (P-R204, V7's 4011)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("says the card needs a click, and it still waits for one", async () => {
    const compose = await drafted(draftedCard());
    compose.engine.decideRefusal = Object.assign(new Error("needs a click"), {
      code: RPC_ERROR_CODES.NEEDS_A_CLICK,
    });
    await sayYes(compose);
    expect(card(compose)).toMatchObject({ outcome: "This one needs a click.", waiting: true });
  });
});
