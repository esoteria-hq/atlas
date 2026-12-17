// Rich interactive dining reservation card with live time-slot chips and confirmation bar.
import { useState } from "react";
import type { ReservationCard } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";

/** Interactive dining card rendered when live DiningSlots availability is present. */
export function InteractiveDiningCard({ card }: { card: ReservationCard }) {
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null);
  const { sendPrompt } = useCardChatAction();
  const availability = card.availability;
  const slots = availability?.slots ?? [];
  const partySize = availability?.party_size;
  const partyLabel = card.party_size ?? (partySize !== undefined ? `Party of ${partySize}` : null);

  const reserveSelected = () => {
    if (!selectedSlot || partySize === undefined) return;
    const platformPart = availability?.platform ? ` via ${availability.platform}` : "";
    const whenPart = card.when ? ` (${card.when})` : "";
    sendPrompt(
      `Reserve ${card.venue} at ${selectedSlot} for ${partySize} guests${platformPart}${whenPart}`,
      `Reserve ${selectedSlot}`,
    );
    setSelectedSlot(null);
  };

  return (
    <CardFrame label={card.venue} compact>
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex min-w-0 items-start gap-2.5">
          <span
            aria-hidden="true"
            className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
          >
            <Icon name="cal" size="s" />
          </span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <div className="flex flex-wrap items-center gap-1.5 select-none">
              <span className="text-faint text-ink-3">{card.category ?? "Dining"}</span>
              {availability?.platform && (
                <span className="rounded-full border border-hair bg-paper px-2 py-px text-faint text-ink-2">
                  {availability.platform}
                </span>
              )}
            </div>
            <CardHeading>{card.venue}</CardHeading>
            <CardSub>{said(card.when, partyLabel, card.location, card.confirmation)}</CardSub>
          </div>
        </div>

        {slots.length > 0 && (
          <div className="flex flex-col gap-2">
            <div
              role="group"
              aria-label="Available seating times"
              className="flex flex-wrap gap-1.5 select-none"
            >
              {slots.map((slot, index) => {
                const isSelected = selectedSlot === slot;
                return (
                  <button
                    key={`${slot}-${index}`}
                    type="button"
                    data-raw="chip"
                    aria-pressed={isSelected}
                    onClick={() => setSelectedSlot(isSelected ? null : slot)}
                    className={cn(
                      "rounded-[10px] border px-2.5 py-1 text-faint font-medium tabular-nums transition-colors",
                      isSelected
                        ? "border-ink bg-ink text-paper"
                        : "border-hair bg-paper text-ink hover:bg-paper-3",
                    )}
                  >
                    {slot}
                  </button>
                );
              })}
            </div>

            {selectedSlot !== null && partySize !== undefined && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-hair bg-paper px-3 py-2">
                <span className="text-faint text-ink-2 select-text">
                  {said(card.venue, selectedSlot, `Party of ${partySize}`)}
                </span>
                <div className="flex items-center gap-1.5 select-none">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setSelectedSlot(null)}
                  >
                    Clear
                  </Button>
                  <Button type="button" variant="primary" size="sm" onClick={reserveSelected}>
                    Reserve {selectedSlot} for {partySize}
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 select-none">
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
