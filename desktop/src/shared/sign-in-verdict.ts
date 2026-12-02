// What the rep's server says of this computer's or browser's sign-in, from its health check's
// answer: refused (401, 403, or 429, the gateway turning away an address that kept sending a wrong
// key) is signed out; 402 is signed in but its Account's Plan doesn't let Atlas work, and why
// (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).
import type { PlanState } from "../contract/generated";
import { isRecord } from "./narrow";

/** Why a signed-in Account's Atlas doesn't work: no Plan yet, being built, no room on the
 * server, or its Plan ended. */
export type PlanVerdict = Exclude<PlanState, "ok">;

/** Refused (signed out), taken, a Plan that stops Atlas, not reached at all, or no server set up
 * here. */
export type SignInVerdict = "signed-in" | "signed-out" | "unreachable" | "not-set-up" | PlanVerdict;

const REFUSED = new Set([401, 403, 429]);
const PLAN_VERDICTS: readonly PlanVerdict[] = ["no-plan", "setting-up", "full", "locked"];

export function isPlanVerdict(verdict: string): verdict is PlanVerdict {
  return (PLAN_VERDICTS as readonly string[]).includes(verdict);
}

export async function verdictOf(response: Response): Promise<SignInVerdict> {
  if (REFUSED.has(response.status)) return "signed-out";
  if (response.status === 402) {
    const view: unknown = await response.json().catch(() => null);
    const said = isRecord(view) && typeof view.plan === "string" ? view.plan : "";
    return isPlanVerdict(said) ? said : "unreachable";
  }
  return response.ok ? "signed-in" : "unreachable";
}

/** What the tray's line and Compose's refusal say while a Plan stops Atlas: the capsule's in
 * eight words at most, with `Open Atlas` where opening Atlas is the fix (FIX-SPEC-PILL P8). */
export const PLAN_WORDS: Record<
  PlanVerdict,
  { tray: string; compose: string; opensAtlas: boolean }
> = {
  "no-plan": { tray: "Start your plan", compose: "Atlas needs a plan.", opensAtlas: true },
  "setting-up": {
    tray: "Setting up",
    compose: "Atlas is being set up. About a minute.",
    opensAtlas: false,
  },
  full: {
    tray: "At capacity",
    compose: "Atlas is at capacity. We'll email you.",
    opensAtlas: false,
  },
  locked: { tray: "Plan ended", compose: "Your plan ended.", opensAtlas: true },
};
