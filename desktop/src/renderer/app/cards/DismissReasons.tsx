// The reasons a dismissed card of Atlas's own work asks for in its place, for a few seconds.
import { useStore } from "@nanostores/react";
import { createContext, type KeyboardEvent, type ReactNode, use } from "react";
import type { ApprovalCard, CardDismissReason } from "../../../contract/generated";
import type { Need } from "../../api/needs";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { CardFrame, CardProblem } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import {
  $whyDismissed,
  type Asking,
  askWhy,
  asksAt,
  endWhy,
  holdWhy,
  type ReasonPlace as Place,
  whyGiven,
} from "../../store/dismiss-reasons";
import { type Decide, DecideContext } from "../approvals/decide-context";
import { focusFree } from "../shell/keep-place";
import { useCardRequest } from "./use-card-request";

export const REASON_WORDS: Record<CardDismissReason, string> = {
  not_useful: "Not useful",
  already_handled: "Already handled",
  wrong_time: "Wrong time",
  stop_bringing: "Stop bringing these",
};
const REASONS = [
  "not_useful",
  "already_handled",
  "wrong_time",
  "stop_bringing",
] as const satisfies readonly CardDismissReason[];

const THANKS: Record<CardDismissReason, string> = {
  not_useful: "Thanks. Atlas will weigh that.",
  already_handled: "Thanks. Atlas will weigh that.",
  wrong_time: "Thanks. Atlas will weigh that.",
  stop_bringing: "Got it. Atlas won't bring cards like this.",
};

/**
 * Where the card inside was drawn, for its Dismiss to ask why there; null outside Needs you and
 * Home.
 */
export const ReasonPlaceContext = createContext<Place | null>(null);

export function ReasonPlace({ place, children }: { place: Place; children: ReactNode }) {
  const asked = useStore($whyDismissed);
  const decide = use(DecideContext);
  const kept = place.list !== "needs" || !!place.need.leaving;
  if (asked && kept && asksAt(asked, place)) return <DismissReasons asked={asked} />;
  const offering: Decide = (cardId, decision, ...rest) => {
    const need = place.list === "needs" && place.need.from === "approval" ? place.need : null;
    const parts = need ? (need.group ?? [need.part]) : [];
    const part = parts.find((each) => each.card.id === cardId);
    const card = part?.card;
    if (need && part && decision === "dismiss" && card?.own_work && dismissable(card)) {
      const { group: _group, ...restNeed } = need;
      const alone: Need = { ...restNeed, key: `why:${cardId}`, part };
      askWhy({
        card: "approval",
        ids: [cardId],
        heading: card.heading || card.summary,
        place: { list: "needs", need: parts.length > 1 ? alone : need },
      });
    }
    decide(cardId, decision, ...rest);
  };
  return (
    <ReasonPlaceContext value={place}>
      <DecideContext value={offering}>{children}</DecideContext>
    </ReasonPlaceContext>
  );
}

const dismissable = (card: ApprovalCard) =>
  card.lifecycle.status === "pending" ||
  (card.lifecycle.status === "failed" && !!card.lifecycle.stuck);

function DismissReasons({ asked }: { asked: Asking }) {
  const engine = useEngine();
  const { busy, problem, request } = useCardRequest();
  const give = (reason: CardDismissReason) =>
    void request(async () => {
      const { accepted } = await engine
        .once("trail.dismiss_reason", { card: asked.card, ids: [...asked.ids], reason })
        .then(answerOf);
      if (!accepted) throw new Error(NOT_KEPT);
      whyGiven(asked, reason);
    }, NOT_KEPT);
  const escape = (event: KeyboardEvent) => {
    if (event.key !== "Escape") return;
    event.stopPropagation();
    endWhy();
  };
  const label = `Why did you dismiss “${asked.heading}”?`;
  const row = (
    <div
      role="group"
      aria-label={label}
      className="flex flex-col gap-2"
      ref={(node) => {
        if (node && focusFree(node.closest("main")))
          node.querySelector<HTMLElement>("button")?.focus();
      }}
      onPointerEnter={() => holdWhy(true)}
      onPointerLeave={() => holdWhy(false)}
      onKeyDown={escape}
    >
      {asked.given ? (
        <p role="status" className="m-0 text-meta text-ink-2">
          {THANKS[asked.given]}
        </p>
      ) : (
        <>
          <p className="m-0 text-meta text-ink-2">Dismissed. Why?</p>
          <div className="flex flex-wrap gap-1.5">
            {REASONS.map((reason) => (
              <Button
                key={reason}
                size="sm"
                variant="quiet"
                disabled={busy}
                onClick={() => give(reason)}
              >
                {REASON_WORDS[reason]}
              </Button>
            ))}
          </div>
          {problem && <CardProblem>{problem}</CardProblem>}
        </>
      )}
    </div>
  );
  if (asked.place.list === "found") return row;
  return (
    <CardFrame label={label} compact>
      {row}
    </CardFrame>
  );
}

const NOT_KEPT = "Atlas couldn't keep that. The card stays dismissed.";
