// Approvals retains actions in progress and recent receipts after their decision buttons leave, each
// one receipt line: its icon, heading and app, Open in its app once it went, its state pill
// ("Sending…", "Sent · $14,000 Grow", "Dismissed") and when it was decided
// (.scratch/home-today-output/issues/05-card-state-in-the-pill.md). Needs you keeps those still in
// flight and the receipts of the last few minutes, so a yes always shows what became of it
// (`recentOnly`); older receipts are on What Atlas did (Akash 2026-10-30).
import { useStore } from "@nanostores/react";
import { useId, useState } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { worthOf } from "../../api/worth";
import { CardStatePill, CardWhy, pillSays } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { clockOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { onApprovals, useApprovals, stuckCard } from "../../store/approvals";
import { FoldRow } from "../home";
import { OpenIn, useCardState } from "./CardActionState";
import { pillWorth } from "./CategoryTag";
import { ICON, sourceOf } from "./card-view-parts";

/** How long a receipt stays on Needs you after its card was decided. */
const RECENT_MS = 10 * 60_000;
/** R95: the settled rows shown before the fold. */
export const RECEIPTS_SHOWN = 3;
/** The most settled rows the fold opens on this page; the rest are on What Atlas did. */
const RECEIPTS_CAP = 50;

/** R95: the page's job is what is blocked, so what was decided is rows, and few. Each is the
 * page's one-line row (44 px, inset hairline, no box): kind icon, title, the state word in the
 * third ink, the time. The ones still moving (`Sending…`) keep their pill and always show, above
 * the three newest settled; the rest fold under one row that opens them in place (up to 50),
 * then `See all in What Atlas did`. */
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
          <FoldRow words="See all in What Atlas did" onOpen={() => navigator.go("trail")} />
        )}
      </ul>
    </section>
  );
}

const decidedAt = (card: ApprovalCard): number => card.decided_at ?? card.proposed_at;

/** One decided card as one row: its mark, its title (with where it went when the mark does not
 * say it), the state word, the time; still moving, its pill; why it didn't go on a line under it. */
function ReceiptRow({ card }: { card: ApprovalCard }) {
  const state = useCardState(card);
  if (!state) return null;
  const heading = card.heading || card.summary;
  const { source, kind } = sourceOf(card);
  const moving = card.status === "sending" || card.status === "unknown";
  const money = { financial: card.financial, worth: worthOf(card), category: card.category };
  const worth = pillWorth(money);
  const time = clockOf(decidedAt(card) * 1000);
  return (
    <li aria-label={heading} data-receipt="" className="flex min-w-0 flex-col">
      <div className="flex min-h-11 min-w-0 items-center gap-3 px-3 text-row">
        <Icon name={ICON[card.kind]} size="s" className="flex-none text-ink-2" />
        <span className="min-w-0 flex-1 truncate" title={heading}>
          <span className="text-ink">{heading}</span>
          {/* The mark says the kind; only a named place is printed after the title. */}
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
          ) : (
            <SettledWord state={state} worth={worth} />
          )}
        </span>
        <span className="flex-none text-meta text-ink-3 tabular-nums">{time}</span>
      </div>
      {state.why && (
        <div className="flex w-full flex-col gap-1 pb-2 pl-10">
          <CardWhy state={state} />
        </div>
      )}
    </li>
  );
}

/** A settled card's state as a word in the third ink, no pill (R95), and after a dot what
 * `pillSays` lets it say of its money ("Sent · $14,000 Grow"). */
function SettledWord({
  state,
  worth: offered,
}: {
  state: NonNullable<ReturnType<typeof useCardState>>;
  worth: ReturnType<typeof pillWorth>;
}) {
  const { worth } = pillSays(state, offered ?? null);
  return (
    <span
      data-card-state={state.tone}
      className="text-meta whitespace-nowrap text-ink-3 tabular-nums"
    >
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
