// What the engine says about a spoken yes on a card: the first yeses of each kind are asked first.

/** "absent": no first-three rule on the card; "passed": this kind's count is 3 or more; an ask:
 * the first yes is asked about first. */
export type SpokenRule = "absent" | "passed" | { question: string; waitMs: number };

/** How long a question waits for its second yes, when the engine names no wait. */
export const CONFIRM_MS = 30_000;

/** The card's rule, failing closed: a key present but malformed reads as "absent". */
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

/** How the lit card was lit, said with a spoken decide: by its arrival on the page, or by the user
 * moving the light to it. */
export type CardLitBy = "arrival" | "opened";

/** The refusal of a spoken decide that must be asked about first. */
export const NEEDS_A_CONFIRM = 4015;
/** The refusal of a spoken decide on a card that is not lit for it. */
export const NEEDS_A_CLICK_CODE = 4011;

export interface ConfirmAsked {
  confirmId: string;
  question: string;
  /** When the engine stops holding the confirm, ms. */
  expiresAt: number | null;
}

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

/** The fields a spoken `approval.decide` adds (`lit`, `confirm_id`), sent only when the card's
 * rule is not "absent", so an engine without the rule never receives a field it doesn't know. */
export interface SpokenDecide {
  lit: CardLitBy;
  confirmId?: string;
  /** This decide is the second yes to a question the user was asked. */
  confirming?: boolean;
}

/** The capsule's spoken decide: its card is the one the press drafted. */
export type CapsuleSpoken = Omit<SpokenDecide, "lit"> & { lit: "drafted" };

export const spokenDecideFields = (
  spoken: SpokenDecide | CapsuleSpoken | undefined,
): Record<string, string> =>
  spoken ? { lit: spoken.lit, ...(spoken.confirmId ? { confirm_id: spoken.confirmId } : {}) } : {};
