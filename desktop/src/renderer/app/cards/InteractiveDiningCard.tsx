// Rich interactive dining reservation card with live time-slot chips and confirmation bar.
import { useState } from "react";
import type { ReservationCard } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { said, useCardChatAction } from "./card-chat-action";
import { FoundFoot, FoundHead, PickChip } from "./found-card";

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
      <FoundHead
        icon="table"
        kind={card.category ?? "Dining"}
        title={card.venue}
        sub={said(card.when, partyLabel, card.location, availability?.platform, card.confirmation)}
      />
      {slots.length > 0 && (
        <div
          role="group"
          aria-label="Available seating times"
          className="flex flex-wrap gap-1.5 select-none"
        >
          {slots.map((slot, index) => (
            <PickChip
              key={`${slot}-${index}`}
              picked={selectedSlot === slot}
              onClick={() => setSelectedSlot(selectedSlot === slot ? null : slot)}
            >
              {slot}
            </PickChip>
          ))}
        </div>
      )}
      <FoundFoot url={card.url}>
        {selectedSlot !== null && partySize !== undefined && (
          <Button type="button" variant="primary" size="sm" onClick={reserveSelected}>
            Reserve {selectedSlot} for {partySize}
          </Button>
        )}
      </FoundFoot>
    </CardFrame>
  );
}
