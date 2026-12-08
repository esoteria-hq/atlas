// Words a spoken press is answered with, kept once so the capsule says what the window says.

/** A spoken verb whose card changed while its words were read. */
export const CARD_CHANGED = "The card changed. Say it again.";

/** A spoken verb the card takes only from a click: a click-only card, an unasked card, a card lit
 * by arrival, or the engine refusing a spoken decide. */
export const NEEDS_A_CLICK = "This one needs a click.";

/** "Forget my figure" said to a card that carries no figure the user gave. */
export const NO_FIGURE_HERE = "No figure of yours on this card.";
