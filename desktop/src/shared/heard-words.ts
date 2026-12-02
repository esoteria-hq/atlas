// Words a spoken press is answered with, kept once so the capsule says what the window says
// (FIX-SPEC-PILL-2 P-R205; FIX-SPEC-QUEUE batch 3): main's capsule and the window's
// renderer/app/shell/heard.ts both import them, so each is typed here alone.

/** A spoken verb whose card changed while its words were read (F1 in the window, P-R205 in the
 * capsule). */
export const CARD_CHANGED = "The card changed. Say it again.";

/** A spoken verb the card takes only from a click: a click-only card, an unasked card, a card lit
 * by arrival, or the engine refusing a spoken decide (4011, V7). */
export const NEEDS_A_CLICK = "This one needs a click.";
