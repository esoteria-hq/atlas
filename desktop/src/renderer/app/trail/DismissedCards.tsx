// Activity's Dismissed cards: those dismissed by the user or withdrawn by Atlas, with Bring back.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { DismissedCard } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { DISMISSED, EXECUTIONS, useDismissedCards } from "../../api/executions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Walk, WalkGroup } from "../../components/walk";
import { attempt } from "../../lib/attempt";
import { useRepZone } from "../../api/settings";
import { shortWhenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { useApprovals } from "../../store/approvals";
import "./trail.css";

export function DismissedCards({ label, find = "" }: { label: string; find?: string }) {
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
      <div data-empty="" className="flex flex-col items-center gap-3 px-6 py-12 text-center">
        <Icon name="undo" size="xl" className="text-ink-3" />
        <b className="text-body font-normal text-ink-2">
          {words ? "No dismissed items match." : "Nothing dismissed."}
        </b>
      </div>
    );
  }
  return (
    <Walk label={label}>
      <WalkGroup name="Dismissed">
        <ul className="trail-cards">
          {shown.map((card) => (
            <DismissedCardLeaf key={`${card.card}:${card.id}`} card={card} />
          ))}
        </ul>
      </WalkGroup>
    </Walk>
  );
}

const NOT_BROUGHT_BACK = "Atlas couldn't bring it back.";

function DismissedCardLeaf({ card }: { card: DismissedCard }) {
  const now = useMinute();
  const zone = useRepZone();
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
    <li
      aria-label={card.heading}
      data-walk-item=""
      className="leaf flex min-w-0 flex-col gap-2 rounded-paper-2 p-4"
    >
      <h3 className="m-0 line-clamp-2 text-body leading-5 font-medium text-ink">{card.heading}</h3>
      {card.withdrawn_reason && (
        <p
          className="m-0 line-clamp-2 text-meta leading-[18px] text-ink-3"
          title={card.withdrawn_reason}
        >
          <span className="font-medium text-ink-2">Withdrawn by Atlas</span>{" "}
          <span>{card.withdrawn_reason}</span>
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {problem}
        </p>
      )}
      <div className="mt-auto flex items-center justify-between gap-3">
        <span className="text-faint text-ink-3">
          {shortWhenOf(card.dismissed_at * 1000, now, zone)}
        </span>
        <Button size="sm" variant="quiet" disabled={busy} onClick={() => void bringBack()}>
          Bring back
        </Button>
      </div>
    </li>
  );
}
