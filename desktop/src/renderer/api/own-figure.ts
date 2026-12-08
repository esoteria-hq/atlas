// The user's own figure for a card, kept in place of Atlas's or forgotten; a refusal comes back as
// words.
import { useState } from "react";
import type { ApprovalValueParams } from "../../contract/generated";
import { reason } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

/** A figure for the card: whole cents in its currency (null forgets it), and its book. */
type OwnFigure = Omit<ApprovalValueParams, "approval_id">;

export function useOwnFigure(cardId: string): {
  say: (figure: OwnFigure) => void;
  /** Why the last figure didn't land; null once one does. */
  problem: string | null;
} {
  const engine = useEngine();
  const [problem, setProblem] = useState<string | null>(null);
  const say = (figure: OwnFigure) => {
    setProblem(null);
    engine.once("approval.value", { approval_id: cardId, ...figure }).catch((error: unknown) => {
      const doing = figure.amount_cents === null ? "forget" : "set";
      setProblem(`Atlas couldn't ${doing} your figure. ${reason(error)}`);
    });
  };
  return { say, problem };
}
