// The rep's own figure for a card (approval.value, "it's worth 30k"): kept in place of Atlas's, or
// forgotten so Atlas's is the card's again. The card hears its new worth as approval.update, as
// every client does; a figure the engine refuses comes back as words for the card to show.
import { useState } from "react";
import type { ApprovalValueParams } from "../../contract/generated";
import { reason } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

/** A figure for the card: whole cents in its currency (null forgets it), and its book. */
export type OwnFigure = Omit<ApprovalValueParams, "approval_id">;

export function useOwnFigure(cardId: string): {
  say: (figure: OwnFigure) => void;
  /** Why the last figure didn't land; null once one does. */
  problem: string | null;
} {
  const engine = useEngine();
  const [problem, setProblem] = useState<string | null>(null);
  const say = (figure: OwnFigure) => {
    setProblem(null);
    engine
      .once("approval.value", { approval_id: cardId, ...figure })
      .catch((error: unknown) => setProblem(`Atlas couldn't set your figure. ${reason(error)}`));
  };
  return { say, problem };
}
