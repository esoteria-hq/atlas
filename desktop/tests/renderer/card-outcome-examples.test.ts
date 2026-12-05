// The engine's card outcome examples: the fake engine decides every example's outcome as the engine
// does.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { CardOutcome } from "../../src/contract/generated";
import { olderEngineOutcome } from "../../src/renderer/app/approvals/older-engine-outcome";
import { engineOutcome, type Kept, type OutcomeCard } from "./fake-card-outcome";

interface Example {
  card: OutcomeCard & { outcome: CardOutcome };
  kept: Kept;
}

const EXAMPLES = JSON.parse(
  readFileSync(resolve(__dirname, "../../../tests/api/card_outcome_examples.json"), "utf8"),
) as Example[];

const named = EXAMPLES.map(
  (example, at) => [`${at} ${example.card.kind} ${example.card.outcome.state}`, example] as const,
);

describe("the engine's card outcome examples", () => {
  it("cover every state", () => {
    expect(new Set(EXAMPLES.map(({ card }) => card.outcome.state)).size).toBe(12);
  });

  it.each(named)("the fake engine decides %s as the engine does", (_, { card, kept }) => {
    const { outcome, ...sent } = card;
    expect(engineOutcome(sent, kept)).toEqual(outcome);
  });

  const fromOlderEngines = named.filter(([, { kept }]) => kept.ending?.kind !== "sent_yourself");

  it.each(fromOlderEngines)("an older engine's card %s reads the same", (_, { card }) => {
    const { outcome, ...sent } = card;
    const reason = outcome.reason?.kind === "rate_limited" ? outcome.reason : null;
    expect(olderEngineOutcome(sent)).toEqual({ ...outcome, reason });
  });
});
