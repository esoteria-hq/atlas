// What became of an approval card, as the engine decided it (`ApprovalCard.outcome`, the engine's
// `api/outcome_views`): where it stands, the words its pill and settled line say, its yes in each
// form and the reason behind it. The app draws these and never works them out; only a card from
// an engine older than `outcome` is worked out here (`older-engine-outcome.ts`).
import type { ApprovalCard, CardOutcome, CardOutcomeState } from "../../../contract/generated";
import type { CardStateTone, SettledTone } from "../../components/card-frame";
import { olderEngineOutcome } from "./older-engine-outcome";

/** The card's outcome: the engine's, or for a card an older engine sent, worked out as it was. */
export const outcomeOf = (card: ApprovalCard): CardOutcome =>
  card.outcome ?? olderEngineOutcome(card);

/** The card's yes under way, as every countdown says it ("Booking", "Saying maybe"). */
export const doing = (card: ApprovalCard): string => outcomeOf(card).yes.under_way;

/** How each state shows: its pill's tone once the user did their part, and its settled line's
 * tone once it settled; null while it waits on the user, and no settled line while Atlas works on
 * it or can't tell whether it went, which stay whole. */
export const LOOK: Record<
  CardOutcomeState,
  { pill: CardStateTone; settled: SettledTone | null } | null
> = {
  waiting: null,
  working: { pill: "working", settled: null },
  cant_tell: { pill: "failure", settled: null },
  went: { pill: "success", settled: "success" },
  handed_back: { pill: "handed", settled: "handed" },
  saved: { pill: "success", settled: "success" },
  failed: { pill: "failure", settled: "failure" },
  expired: { pill: "quiet", settled: "quiet" },
  cancelled: { pill: "quiet", settled: "quiet" },
  denied: { pill: "quiet", settled: "quiet" },
  dismissed: { pill: "quiet", settled: "quiet" },
  withdrawn: { pill: "quiet", settled: "quiet" },
};
