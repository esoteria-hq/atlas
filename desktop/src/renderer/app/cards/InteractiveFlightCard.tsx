// Rich interactive flight card with fare rules, live reprice, booking, and void/change actions.
import { useState } from "react";
import type { FlightCard } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { said, useCardChatAction } from "./card-chat-action";
import { FoldKey, FoundFacts, FoundFoot, FoundHead } from "./found-card";

/** Interactive flight card rendered when structured fare or booking metadata is present. */
export function InteractiveFlightCard({ card }: { card: FlightCard }) {
  const [rulesOpen, setRulesOpen] = useState(true);
  const { sendPrompt } = useCardChatAction();
  const fare = card.fare;
  const booking = card.booking;

  const voidBadge = fare?.void_window ?? (booking?.voidable ? "24h free void" : null);

  const ruleEntries = [
    fare?.carry_on ? { label: "Carry-on", value: fare.carry_on } : null,
    fare?.change_fee ? { label: "Changes", value: fare.change_fee } : null,
    fare?.refund_policy ? { label: "Refund", value: fare.refund_policy } : null,
    fare?.void_window ? { label: "Void window", value: fare.void_window } : null,
  ].filter((entry): entry is { label: string; value: string } => entry !== null);

  const bookInChat = () => {
    const offerPart = booking?.offer_id ? ` (offer ${booking.offer_id})` : "";
    const pricePart = card.price ? ` for ${card.price}` : "";
    sendPrompt(
      `Book flight ${card.airline} on ${card.route}${pricePart}${offerPart}`,
      "Book flight",
    );
  };

  const checkLiveFare = () => {
    const offerPart = booking?.offer_id ? ` (offer ${booking.offer_id})` : "";
    sendPrompt(
      `Check live fare for ${card.airline} on ${card.route}${offerPart}`,
      "Check live fare",
    );
  };

  const voidOrCancel = () => {
    const ref = booking?.booking_ref ?? card.confirmation ?? "";
    sendPrompt(
      `Void or cancel flight booking ${ref} (${card.airline}, ${card.route})`.trim(),
      "Void flight",
    );
  };

  const changeFlight = () => {
    const ref = booking?.booking_ref ?? card.confirmation ?? "";
    sendPrompt(
      `Change flight booking ${ref} (${card.airline}, ${card.route})`.trim(),
      "Change flight",
    );
  };

  const ref = booking?.booking_ref;
  return (
    <CardFrame label={card.route} compact>
      <FoundHead
        icon="flight"
        kind="Flight"
        title={card.route}
        sub={said(card.airline, fare?.summary, ref ? `Ref ${ref}` : card.confirmation)}
        figure={card.price}
        under={ruleEntries.some((entry) => entry.value === voidBadge) ? null : voidBadge}
      />
      <Leg from={card.departure} to={card.arrival} stops={card.stops} />
      {rulesOpen && ruleEntries.length > 0 && <FoundFacts facts={ruleEntries} />}
      <FoundFoot
        url={card.url}
        left={
          ruleEntries.length > 0 && (
            <FoldKey
              open={rulesOpen}
              label={rulesOpen ? "Hide fare rules" : "Fare rules"}
              onToggle={() => setRulesOpen((open) => !open)}
            >
              Fare rules
            </FoldKey>
          )
        }
      >
        {ref ? (
          <>
            {booking.voidable && (
              <Button type="button" variant="quiet" size="sm" onClick={voidOrCancel}>
                Void / Cancel
              </Button>
            )}
            <Button type="button" variant="quiet" size="sm" onClick={changeFlight}>
              Change flight
            </Button>
          </>
        ) : (
          booking?.offer_id && (
            <Button type="button" variant="quiet" size="sm" onClick={checkLiveFare}>
              Check live fare
            </Button>
          )
        )}
        {!ref && booking?.bookable && (
          <Button type="button" variant="primary" size="sm" onClick={bookInChat}>
            Book in chat
          </Button>
        )}
      </FoundFoot>
    </CardFrame>
  );
}

/** The way there: when it leaves, how it goes, when it lands. */
function Leg({ from, to, stops }: { from: string; to: string | null; stops: string | null }) {
  return (
    <div className="flex min-w-0 items-center gap-3 text-meta font-medium text-ink select-text">
      <span className="flex-none">{from}</span>
      {to && (
        <>
          <span className="sr-only"> → </span>
          <span className="flex min-w-6 flex-1 items-center gap-2 text-faint font-normal text-ink-3">
            <i aria-hidden="true" className="h-px flex-1 bg-hair" />
            {stops}
            <i aria-hidden="true" className="h-px flex-1 bg-hair" />
          </span>
          <span className="flex-none">{to}</span>
        </>
      )}
    </div>
  );
}
