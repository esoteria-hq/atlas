// A waiting Quote card's months for its Atlas mailboxes (approval.quote_months, the card's 1, 3 and
// 12 buttons): the engine prices the mailboxes, their domains and the total again, and the card
// hears them as approval.update, as every client does; months it refuses come back as its words.
import { use, useState } from "react";
import { reason } from "../../shared/engine-client";
import { EngineContext } from "./engine-context";

/** `choose` is null where no engine serves the card. */
export function useQuoteMonths(
  cardId: string,
  contentRevision = 1,
): {
  choose: ((months: number) => void) | null;
  /** Why the last months didn't land; null once one does. */
  problem: string | null;
} {
  const engine = use(EngineContext);
  const [problem, setProblem] = useState<string | null>(null);
  const choose = (months: number) => {
    setProblem(null);
    engine
      ?.once("approval.quote_months", {
        approval_id: cardId,
        months,
        expected_revision: contentRevision,
      })
      .catch((error: unknown) => setProblem(reason(error)));
  };
  return { choose: engine ? choose : null, problem };
}
