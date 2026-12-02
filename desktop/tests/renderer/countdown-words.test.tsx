// Every countdown says a card's yes the same way: the main window and Compose ("Booking in 5 s")
// and the spoken hint ("Booking in 5 seconds"), each the yes under way as the engine says it on
// the card (`outcome.yes`), never with "it".
import { expect, it } from "vitest";
import { actableOf } from "../../src/renderer/app/approvals/card-voice";
import { engineOutcome } from "./fake-card-outcome";
import { PRICING_DRAFT } from "./fake-execution-reviews";

it("a spoken yes is under way as the card's outcome says it", () => {
  for (const yes_word of ["Book", "Send", "Maybe", "Cancel meeting", "Spend credits"]) {
    const card = { ...PRICING_DRAFT, yes_word };
    const outcome = engineOutcome(card);
    expect(actableOf({ ...card, outcome }).yes).toBe(outcome.yes.under_way);
  }
});
