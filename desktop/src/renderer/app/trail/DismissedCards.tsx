// What Atlas did's Dismissed list (GLOSSARY: Card attention): the cards the rep dismissed, and the
// Atlas cards Atlas withdrew saying why ("Withdrawn by Atlas: …"), newest first, each its heading,
// when and Bring back (`trail.bring_back`): an Atlas card returns to Home
// with the approval cards its Dismiss took along, an approval card waits for a yes again; one
// whose work its Dismiss stopped has its Open item looked at again, which a toast says. A
// refusal says the engine's reason on its row, which stays, and so does one it didn't take. Nothing dismissed: nothing is drawn.
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { DismissedCard } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { DISMISSED, EXECUTIONS, useDismissedCards } from "../../api/executions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { shortWhenOf } from "../../lib/time";
import { useApprovals } from "../../store/approvals";

export function DismissedCards() {
  const read = useDismissedCards();
  const cards = read.data?.cards ?? [];
  if (!cards.length) return null;
  return (
    <section aria-label="Dismissed" className="flex flex-col gap-2">
      <h2 className="m-0 text-meta font-medium text-ink-2">Dismissed</h2>
      <ul className="m-0 flex list-none flex-col rounded-sheet bg-paper-2 p-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>li+li]:border-t [&>li+li]:border-hair-2">
        {cards.map((card) => (
          <DismissedRow key={`${card.card}:${card.id}`} card={card} />
        ))}
      </ul>
    </section>
  );
}

const NOT_BROUGHT_BACK = "Atlas couldn't bring it back.";

function DismissedRow({ card }: { card: DismissedCard }) {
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
          // Its work was stopped, so nothing comes back to show until Atlas has looked again.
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
    <li aria-label={card.heading} className="flex flex-col gap-1 px-4 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <Icon
          name={card.card === "approval" ? "check" : "doc"}
          size="s"
          className="flex-none text-ink-3"
        />
        <span className="min-w-0 flex-1 truncate text-ink">{card.heading}</span>
        <span className="flex-none text-meta text-ink-3 tabular-nums">
          {shortWhenOf(card.dismissed_at * 1000)}
        </span>
        <Button size="sm" variant="quiet" disabled={busy} onClick={() => void bringBack()}>
          Bring back
        </Button>
      </div>
      {card.withdrawn_reason && (
        <p className="m-0 pl-7 text-meta text-ink-2">Withdrawn by Atlas: {card.withdrawn_reason}</p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {problem}
        </p>
      )}
    </li>
  );
}
