// A drafted card says whether this press asked for it, every time it is made (FIX-SPEC-PILL-2,
// the safety read's note on P-R197: a default of "asked" fails open). Made without it, the card
// fails closed: a spoken yes decides nothing.
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { DraftedCard, type DraftedCardPorts } from "../../src/main/compose/drafted-card";
import { draftedCard } from "./compose-harness";

describe("a drafted card's `asked` (P-R197)", () => {
  it("has no default, and without it a spoken yes decides nothing", () => {
    const decided: string[] = [];
    const ports: DraftedCardPorts = {
      decide: async (card: string) => {
        decided.push(card);
        return draftedCard() as ApprovalCard;
      },
      revise: async () => draftedCard(),
      value: async () => draftedCard(),
      show: () => undefined,
      cue: () => undefined,
      settled: () => undefined,
      left: () => undefined,
      onChange: () => () => undefined,
    };
    const Made = DraftedCard as unknown as new (
      card: ApprovalCard,
      ports: DraftedCardPorts,
    ) => DraftedCard;
    // @ts-expect-error `asked` is required: a card is never assumed asked for.
    void new DraftedCard(draftedCard(), ports);
    const card = new Made(draftedCard(), ports);
    card.decide("approve", "spoken");
    expect(decided).toEqual([]);
    expect(card.view.outcome).toBe("This one needs a click.");
  });
});
