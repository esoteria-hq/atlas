// The capsule's spoken yes and the engine's first-three count (V7; FIX-SPEC-QUEUE batch 3): a
// spoken decide on a card the press drafted says `lit: "drafted"` when the card's engine holds
// the count, and never otherwise; a 4015 opens the confirm from the refusal's own data, a second
// yes goes once more with its confirm id, and any 4015 the capsule cannot use needs a click.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EngineError } from "../../src/shared/engine-client";
import { draftedCard } from "./compose-harness";
import { drafted, say, shownCard } from "./compose-card-press";

type Card = ReturnType<typeof draftedCard>;
const QUESTION = "Send it to Priya?";
const ruled = (rule: unknown): Card => ({ ...draftedCard(), spoken_confirm: rule }) as Card;
const TOKEN = { confirm_id: "c-1", question: QUESTION, expires_at: Date.now() / 1000 + 30 };

async function spokenYes(compose: Awaited<ReturnType<typeof drafted>>, words = "send it") {
  compose.engine.reading = {
    verb: "approve",
    phrase_ids: [],
    words: null,
    amount: null,
    currency: null,
    book: null,
  };
  await say(compose, words);
}

describe("the capsule's spoken decide and V7", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("carries no lit to an engine without the rule", async () => {
    const compose = await drafted([draftedCard()]);
    await spokenYes(compose);
    expect(compose.engine.decisions).toHaveLength(1);
    expect(compose.engine.decidedSpoken).toEqual([undefined]);
  });

  it("says lit drafted when the count is passed", async () => {
    const compose = await drafted([ruled(null)]);
    await spokenYes(compose);
    expect(compose.engine.decidedSpoken).toEqual([{ lit: "drafted" }]);
  });

  it("says lit drafted on the yes that confirms an ask", async () => {
    const compose = await drafted([ruled({ question: QUESTION, wait_ms: 30_000 })]);
    await spokenYes(compose);
    expect(compose.engine.decisions).toEqual([]);
    await spokenYes(compose, "yes");
    expect(compose.engine.decidedSpoken).toEqual([{ lit: "drafted", confirming: true }]);
  });

  it("a 4015 to a first yes opens the confirm from the refusal; the yes goes with its id", async () => {
    const compose = await drafted([ruled(null)]);
    compose.engine.decideRefusal = new EngineError(4015, "Ask first.", TOKEN);
    await spokenYes(compose);
    expect(shownCard(compose)?.confirm).toMatchObject({ question: QUESTION });
    await spokenYes(compose, "yes");
    expect(compose.engine.decidedSpoken).toEqual([
      { lit: "drafted" },
      { lit: "drafted", confirmId: "c-1", confirming: true },
    ]);
  });

  it.each([
    ["no data", undefined],
    ["a blank question", { confirm_id: "c-2", question: " " }],
  ])("a 4015 with %s needs a click", async (_, data) => {
    const compose = await drafted([ruled(null)]);
    compose.engine.decideRefusal = new EngineError(4015, "Ask first.", data);
    await spokenYes(compose);
    expect(shownCard(compose)?.confirm).toBeUndefined();
    expect(shownCard(compose)?.outcome).toBe("This one needs a click.");
    expect(compose.engine.decisions).toHaveLength(1);
  });
});
