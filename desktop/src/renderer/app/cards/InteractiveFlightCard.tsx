// Rich interactive flight card with fare rules, live reprice, booking, and void/change actions.
import { useState } from "react";
import type { FlightCard } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { said, useCardChatAction } from "./card-chat-action";

/** Interactive flight card rendered when structured fare or booking metadata is present. */
export function InteractiveFlightCard({ card }: { card: FlightCard }) {
  const [rulesOpen, setRulesOpen] = useState(true);
  const { sendPrompt } = useCardChatAction();
  const fare = card.fare;
  const booking = card.booking;

  const times = card.arrival === null ? card.departure : `${card.departure} → ${card.arrival}`;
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

  return (
    <CardFrame label={card.route} compact>
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex min-w-0 items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-2.5">
            <span
              aria-hidden="true"
              className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
            >
              <Icon name="sales" size="s" />
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-faint text-ink-3 select-none">
                  {said("Flight", fare?.summary)}
                </span>
                {booking?.booking_ref && (
                  <span className="rounded-full border border-hair bg-paper px-2 py-px font-mono text-faint text-ink select-text">
                    Ref {booking.booking_ref}
                  </span>
                )}
              </div>
              <CardHeading>{card.route}</CardHeading>
              <CardSub>{said(card.airline, times, card.stops, card.confirmation)}</CardSub>
            </div>
          </div>
          {(card.price || voidBadge) && (
            <div className="flex flex-none flex-col items-end gap-1">
              {card.price && (
                <span className="text-title font-medium text-ink tabular-nums select-text">
                  {card.price}
                </span>
              )}
              {voidBadge && (
                <span className="rounded-full border border-hair bg-paper px-2 py-px text-faint text-ink-2 select-none">
                  {voidBadge}
                </span>
              )}
            </div>
          )}
        </div>

        {ruleEntries.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2 select-none">
              <span className="text-faint text-ink-3">
                {fare?.summary ? `Fare rules · ${fare.summary}` : "Fare rules"}
              </span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-expanded={rulesOpen}
                onClick={() => setRulesOpen((open) => !open)}
              >
                {rulesOpen ? "Hide fare rules" : "Fare rules"}
              </Button>
            </div>
            {rulesOpen && (
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {ruleEntries.map((entry) => (
                  <div
                    key={entry.label}
                    className="rounded-[10px] border border-hair-2 bg-paper px-2.5 py-1.5 text-faint"
                  >
                    <span className="font-medium text-ink select-none">{entry.label}: </span>
                    <span className="text-ink-2 select-text">{entry.value}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 select-none">
          {booking?.booking_ref ? (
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
          ) : booking?.bookable ? (
            <>
              <Button type="button" variant="primary" size="sm" onClick={bookInChat}>
                Book in chat
              </Button>
              <Button type="button" variant="quiet" size="sm" onClick={checkLiveFare}>
                Check live fare
              </Button>
            </>
          ) : booking?.offer_id ? (
            <Button type="button" variant="quiet" size="sm" onClick={checkLiveFare}>
              Check live fare
            </Button>
          ) : null}
          <a
            href={card.url}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "quiet", size: "sm" })}
          >
            Open
          </a>
        </div>
      </div>
    </CardFrame>
  );
}
