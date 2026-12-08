// How a card sends the user's decision; provided by the view showing the transcript.
import { createContext } from "react";
import type { ApprovalDecision, DecisionBy } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
import type { DraftSubmission } from "../../store/card-drafts";
import type { SpokenDecide } from "../../../shared/spoken-rule";

export type Decide = (
  cardId: string,
  decision: ApprovalDecision,
  by: DecisionBy,
  edits?: CardEdits,
  expectedRevision?: number,
  decisionId?: string,
  draft?: DraftSubmission,
  allowRecipients?: boolean,
  spoken?: SpokenDecide,
) => void;

/** How a card sends the user's decision; the view showing the transcript provides it. */
export const DecideContext = createContext<Decide>(() => undefined);
