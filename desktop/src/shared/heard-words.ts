// Words a spoken press is answered with, kept once so the capsule says what the window says.
import type { ApprovalCard } from "../contract/generated";

/** A spoken verb whose card changed while its words were read. */
export const CARD_CHANGED = "The card changed. Say it again.";

/** A spoken verb the card takes only from a click: a click-only card, an unasked card, a card lit
 * by arrival, or the engine refusing a spoken decide. */
export const NEEDS_A_CLICK = "This one needs a click.";

/** "Forget my figure" said to a card that carries no figure the user gave. */
export const NO_FIGURE_HERE = "No figure of yours on this card.";

/** "Forget my figure" said to a card that pays, which takes no figure, as the engine says. */
export const PAYMENT_HAS_NO_WORTH = "A payment has no worth to set.";

/** Why "forget my figure" can't act on `card`, or null when it carries the user's figure. */
export function cantForgetFigure(card: Pick<ApprovalCard, "charge" | "value">): string | null {
  if (card.charge && !card.charge.cancels) return PAYMENT_HAS_NO_WORTH;
  return card.value?.by === "rep" ? null : NO_FIGURE_HERE;
}
