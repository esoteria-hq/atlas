// What the engine says about a spoken yes on a card (V7; FIX-SPEC-QUEUE Q4, Q-R12): the steward's
// law L5 asks the first three spoken yeses of each kind of action first ("Send it to Priya?") and
// lets the rest act at once, and the engine holds that count. The contract has none of V7's fields
// yet, so they are read and typed here alone, with `Reflect.get`; when the engine ships V7 and the
// contract is regenerated, this is the one file to change. Until then no real card carries
// `spoken_confirm`, every card reads "absent", and the window keeps today's rules.

/** "absent": this engine has no first-three rule (the key is not on the card). "passed": the key
 * is there and null: this kind's count is 3 or more. An ask: the first yes is asked about first. */
export type SpokenRule = "absent" | "passed" | { question: string; waitMs: number };

/** How long a question waits for its second yes, when the engine names no wait. */
export const CONFIRM_MS = 30_000;

/** The card's rule, failing closed: a key present but malformed reads as "absent", so an
 * arrival-lit card then takes safe words only, as before V7. */
export function spokenRuleOf(card: object): SpokenRule {
  if (!Reflect.has(card, "spoken_confirm")) return "absent";
  const rule: unknown = Reflect.get(card, "spoken_confirm");
  if (rule === null) return "passed";
  if (typeof rule !== "object" || Array.isArray(rule)) return "absent";
  const question: unknown = Reflect.get(rule, "question");
  if (typeof question !== "string" || !question.trim()) return "absent";
  const wait: unknown = Reflect.get(rule, "wait_ms");
  const waitMs = typeof wait === "number" && Number.isFinite(wait) && wait > 0 ? wait : CONFIRM_MS;
  return { question, waitMs };
}

/** How the lit card was lit, said to the engine with a spoken decide (Q-R3): by its arrival on the
 * page, or by the user moving the light to it. ("drafted" is the capsule's, batch 3.) */
export type LitBy = "arrival" | "opened";

/** V7's refusal of a spoken decide that must be asked about first (to come), and its data. */
export const NEEDS_A_CONFIRM = 4015;
/** The contract's refusal of a spoken decide on a card that is not lit for it (in it today). */
export const NEEDS_A_CLICK_CODE = 4011;

export interface ConfirmAsked {
  confirmId: string;
  question: string;
  /** When the engine stops holding the confirm, ms. */
  expiresAt: number | null;
}

/** A 4015 refusal's data, or null when it carries no confirm id. */
export function confirmAskedOf(data: unknown): ConfirmAsked | null {
  if (typeof data !== "object" || data === null) return null;
  const confirmId: unknown = Reflect.get(data, "confirm_id");
  const question: unknown = Reflect.get(data, "question");
  const expires: unknown = Reflect.get(data, "expires_at");
  if (typeof confirmId !== "string" || !confirmId) return null;
  return {
    confirmId,
    question: typeof question === "string" ? question : "",
    expiresAt: typeof expires === "number" && Number.isFinite(expires) ? expires * 1000 : null,
  };
}

/** The fields V7 adds to a spoken `approval.decide` (`lit`, `confirm_id`), sent only when the
 * card's rule is not "absent", so an engine without V7 never receives a field it does not know. */
export interface SpokenDecide {
  lit: LitBy;
  confirmId?: string;
  /** This decide is the second yes to a question the user was asked. */
  confirming?: boolean;
}

/** The capsule's spoken decide: its card is the one the press drafted (V7's `lit: "drafted"`). */
export type CapsuleSpoken = Omit<SpokenDecide, "lit"> & { lit: "drafted" };

export const spokenDecideFields = (
  spoken: SpokenDecide | CapsuleSpoken | undefined,
): Record<string, string> =>
  spoken ? { lit: spoken.lit, ...(spoken.confirmId ? { confirm_id: spoken.confirmId } : {}) } : {};
