// The reasons a dismissed card of Atlas's own work asks for in its place, for a few seconds (ESO-156):
// one tap each, kept beside the dismissal (`trail.dismiss_reason`) for what Atlas learns; Stop
// bringing these is also a rule in the user's Preferences. Pressing none leaves the Dismiss as it
// was. `ReasonPlace` is put around a card where Needs you and Home draw it (and work a notice
// opened): while the store asks about that card it draws the reasons instead, and otherwise it
// hands the card, or a card group, the place its Dismiss offers them in. A chat's cards are never
// put in one, so they never ask.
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
import { type Decide, DecideContext } from "../approvals/ApprovalCardView";
import { focusFree } from "../shell/keep-place";
import { useCardRequest } from "./use-card-request";

/** Each reason's words. */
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

/** Where the card inside was drawn, for its Dismiss to ask why there; null outside Needs you and
 * Home (a chat, a card opened on its own). */
export const ReasonPlaceContext = createContext<Place | null>(null);

export function ReasonPlace({ place, children }: { place: Place; children: ReactNode }) {
  const asked = useStore($whyDismissed);
  const decide = use(DecideContext);
  // A listed card whose Dismiss was refused is drawn as itself, its problem said, never asked about.
  const kept = place.list !== "needs" || !!place.need.leaving;
  if (asked && kept && asksAt(asked, place)) return <DismissReasons asked={asked} />;
  // An approval card's Dismiss, pressed or spoken, goes through here: it asks why at the press,
  // waiting or stuck. One card of a group asks in a place of its own beside the group, which stays.
  const offering: Decide = (cardId, decision, ...rest) => {
    const need = place.list === "needs" && place.need.from === "approval" ? place.need : null;
    const parts = need ? (need.group ?? [need.part]) : [];
    const part = parts.find((each) => each.card.id === cardId);
    const card = part?.card;
    if (need && part && decision === "dismiss" && card?.own_work && dismissable(card)) {
      const alone: Need = { ...need, key: `why:${cardId}`, part, group: undefined };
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

/** Whether a Dismiss of `card` takes it off: it waits, or its yes failed and it is stuck. */
const dismissable = (card: ApprovalCard) => card.status === "pending" || !!card.stuck;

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
    // The card it stands for is gone: Escape ends the row and closes nothing around it.
    event.stopPropagation();
    endWhy();
  };
  const label = `Why did you dismiss “${asked.heading}”?`;
  const row = (
    <div
      role="group"
      aria-label={label}
      className="flex flex-col gap-2"
      // The Dismiss key that held focus went with its card: the reasons take it, by the rule.
      ref={(node) => {
        if (node && focusFree(node.closest("main")))
          node.querySelector<HTMLElement>("button")?.focus();
      }}
      // Under the pointer the row waits, so a reason is never taken away mid-aim.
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
