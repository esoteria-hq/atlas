// What the engine says about a spoken yes on a card: the first yeses of each kind are asked first.
import type { ApprovalCard } from "../contract/generated";

/** "absent": no first-three rule, as on a card Atlas proposes; "passed": this kind's count is 3
 * or more; an ask: the first yes is asked about first. */
export type SpokenRule = "absent" | "passed" | { question: string; waitMs: number };

/** How long a question waits for its second yes, when the engine names no wait. */
export const CONFIRM_MS = 30_000;

/** An approval card's rule, which the engine sends on every one. */
export function spokenRuleOf(
  card: Pick<ApprovalCard, "spoken_confirm">,
): Exclude<SpokenRule, "absent"> {
  const ask = card.spoken_confirm;
  return ask ? { question: ask.question, waitMs: ask.wait_ms ?? CONFIRM_MS } : "passed";
}

/** How the lit card was lit, said with a spoken decide: by its arrival on the page, or by the user
 * moving the light to it. */
export type LitBy = "arrival" | "opened";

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

/** The fields a spoken `approval.decide` adds (`lit`, `confirm_id`). */
export interface SpokenDecide {
  lit: LitBy;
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
