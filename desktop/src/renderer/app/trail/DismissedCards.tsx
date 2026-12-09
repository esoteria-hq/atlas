// Activity's Dismissed list: cards dismissed by the user or withdrawn by Atlas, with Bring back.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { DismissedCard } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { DISMISSED, EXECUTIONS, useDismissedCards } from "../../api/executions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { shortWhenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { useApprovals } from "../../store/approvals";
import { CARD_ROWS, DAY_CARD } from "./trail-rows";

export function DismissedCards({ find = "" }: { find?: string }) {
  const read = useDismissedCards();
  const cards = read.data?.cards ?? [];
  const words = find.trim().toLowerCase();
  const shown = words
    ? cards.filter((card) =>
        `${card.heading} ${card.withdrawn_reason ?? ""}`.toLowerCase().includes(words),
      )
    : cards;
  if (!shown.length) {
    return (
      <div
        data-empty=""
        className="flex flex-col items-center gap-2 rounded-sheet bg-paper-2 px-6 py-12 text-center shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        <b className="text-body font-normal text-ink-2">
          {words ? "No dismissed items match." : "Nothing dismissed."}
        </b>
      </div>
    );
  }
  return (
    <section aria-label="Dismissed" className="flex flex-col gap-2">
      <ul className={`${DAY_CARD} ${CARD_ROWS}`}>
        {shown.map((card) => (
          <DismissedRow key={`${card.card}:${card.id}`} card={card} />
        ))}
      </ul>
    </section>
  );
}

const NOT_BROUGHT_BACK = "Atlas couldn't bring it back.";

function DismissedRow({ card }: { card: DismissedCard }) {
  const now = useMinute();
  const engine = useEngine();
  const queries = useQueryClient();
  const approvals = useApprovals();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function bringBack() {
    setBusy(true);
    setProblem(null);
    const done = await attempt(
      engine
        .once("trail.bring_back", {
          card: card.card,
          id: card.id,
        })
        .then(answerOf)
        .then(async ({ accepted, brought }) => {
          if (!accepted) {
            setProblem(NOT_BROUGHT_BACK);
            return;
          }
          if (brought === "check")
            toast(
              `Atlas is looking at “${card.heading}” again. You'll get a fresh card if it still needs you.`,
            );
          approvals.refresh();
          await Promise.all([
            queries.invalidateQueries({ queryKey: DISMISSED }),
            queries.invalidateQueries({ queryKey: EXECUTIONS }),
          ]);
        }),
    );
    if (!done.ok) setProblem(done.error instanceof Error ? done.error.message : NOT_BROUGHT_BACK);
    setBusy(false);
  }
  return (
    <li aria-label={card.heading} className="flex flex-col gap-1.5 px-4 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <span className="grid size-[30px] flex-none place-items-center rounded-[10px] bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
          <Icon name={card.card === "approval" ? "check" : "doc"} size="s" />
        </span>
        <span className="min-w-0 flex-1 truncate text-body text-ink">{card.heading}</span>
        <span className="flex-none text-faint text-ink-3 tabular-nums">
          {shortWhenOf(card.dismissed_at * 1000, now)}
        </span>
        <Button size="sm" variant="quiet" disabled={busy} onClick={() => void bringBack()}>
          Bring back
        </Button>
      </div>
      {card.withdrawn_reason && (
        <p className="m-0 flex flex-wrap items-baseline gap-1.5 pl-[42px] text-meta text-ink-3">
          <span className="rounded-[6px] bg-paper-3 px-1.5 py-0.5 text-faint font-medium text-ink-2">
            Withdrawn by Atlas
          </span>
          <span>{card.withdrawn_reason}</span>
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 pl-[42px] text-meta font-medium text-ink">
          {problem}
        </p>
      )}
    </li>
  );
}
