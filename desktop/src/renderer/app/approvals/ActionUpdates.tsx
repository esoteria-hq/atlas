// Actions in progress and recent receipts on Needs you, one receipt line each.
import { useStore } from "@nanostores/react";
import { useId, useState } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { worthOf } from "../../api/worth";
import { CardStatePill, CardWhy, pillSays } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { useRepZone } from "../../api/settings";
import { clockIn } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { onApprovals, useApprovals, stuckCard } from "../../store/approvals";
import { FoldRow } from "../home";
import { OpenIn, useCardState } from "./CardActionState";
import { pillWorth } from "./CategoryTag";
import { ICON } from "./card-icons";
import { sourceOf } from "./card-view-parts";

const RECENT_MS = 10 * 60_000;
export const RECEIPTS_SHOWN = 3;
const RECEIPTS_CAP = 50;

export function ActionUpdates({ recentOnly = false }: { recentOnly?: boolean } = {}) {
  const { parts } = useStore(useApprovals().$approvals);
  const [open, setOpen] = useState(false);
  const rest = useId();
  const navigator = useNavigator();
  const actions = parts.filter(
    (part) => onApprovals(part) && part.card.status !== "pending" && !stuckCard(part.card),
  );
  const progress = actions.filter(
    ({ card }) => card.status === "sending" || card.status === "unknown",
  );
  const since = useNow(60_000) - RECENT_MS;
  const receipts = actions
    .filter(({ card }) => card.status !== "sending" && card.status !== "unknown")
    .filter(({ card }) => !recentOnly || decidedAt(card) * 1000 > since)
    .sort((a, b) => decidedAt(b.card) - decidedAt(a.card));
  if (!progress.length && !receipts.length) return null;
  const shown = receipts.slice(0, open ? RECEIPTS_CAP : RECEIPTS_SHOWN);
  const folded = receipts.length - RECEIPTS_SHOWN;
  return (
    <section aria-label="Action updates" className="flex flex-col gap-3">
      <SectionLabel count={progress.length + receipts.length}>Action updates</SectionLabel>
      <ul
        id={rest}
        data-action-updates=""
        className="m-0 flex list-none flex-col p-0 [&>li+li>div:first-child]:border-t [&>li+li>div:first-child]:border-hair-2"
      >
        {[...progress, ...shown].map(({ card }) => (
          <ReceiptRow key={card.id} card={card} />
        ))}
        {folded > 0 && !open && (
          <FoldRow
            words={`${folded} more`}
            expanded={false}
            controls={rest}
            onOpen={() => setOpen(true)}
          />
        )}
        {open && receipts.length > RECEIPTS_CAP && (
          <FoldRow words="See all in Activity" onOpen={() => navigator.go("trail")} />
        )}
      </ul>
    </section>
  );
}

const decidedAt = (card: ApprovalCard): number =>
  (card.lifecycle.status !== "pending" ? card.lifecycle.decided_at : null) ?? card.proposed_at;

function ReceiptRow({ card }: { card: ApprovalCard }) {
  const state = useCardState(card);
  const zone = useRepZone();
  if (!state) return null;
  const heading = card.heading || card.summary;
  const { source, kind } = sourceOf(card);
  const moving = card.status === "sending" || card.status === "unknown";
  const money = { financial: card.financial, worth: worthOf(card), category: card.category };
  const worth = pillWorth(money);
  const time = clockIn(decidedAt(card) * 1000, zone);
  return (
    <li aria-label={heading} data-receipt="" className="flex min-w-0 flex-col">
      <div className="flex min-h-11 min-w-0 items-center gap-3 px-3 text-row">
        <Icon name={ICON[card.kind]} size="s" className="flex-none text-ink-2" />
        <span className="min-w-0 flex-1 truncate" title={heading}>
          <span className="text-ink">{heading}</span>
          {source ? (
            <span className="text-meta text-ink-3"> · {source}</span>
          ) : (
            <span className="sr-only"> · {kind}</span>
          )}
        </span>
        <OpenIn card={card} />
        <span role="status" className="flex flex-none">
          {moving ? (
            <CardStatePill state={state} worth={worth} />
          ) : state.tone === "success" ? (
            <CardStatePill
              state={state.word === "Sent" ? { ...state, word: "Sent on your yes" } : state}
              worth={worth}
            />
          ) : (
            <SettledWord state={state} worth={worth} />
          )}
        </span>
        <span className="flex-none text-meta text-ink-3">{time}</span>
      </div>
      {state.why && (
        <div className="flex w-full flex-col gap-1 pb-2 pl-10">
          <CardWhy state={state} />
        </div>
      )}
    </li>
  );
}

function SettledWord({
  state,
  worth: offered,
}: {
  state: NonNullable<ReturnType<typeof useCardState>>;
  worth: ReturnType<typeof pillWorth>;
}) {
  const { worth } = pillSays(state, offered ?? null);
  return (
    <span data-card-state={state.tone} className="text-meta whitespace-nowrap text-ink-3">
      {state.word}
      {worth && (
        <>
          {" · "}
          {worth.amount && <span className="font-medium text-ink">{worth.amount} </span>}
          {worth.word}
        </>
      )}
    </span>
  );
}
