// Rich interactive event and movie showtimes card with expandable synopsis and showtime chips.
import { useState } from "react";
import type { EventCard, EventShowtime } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Button, buttonVariants } from "../../components/ui/button";
import { said, useCardChatAction } from "./card-chat-action";
import { FoldKey, FoundFoot, FoundHead, PickChip } from "./found-card";

const INITIAL_SHOWTIMES = 8;

function showtimeLabel(entry: EventShowtime): string {
  return entry.format ? `${entry.time} ${entry.format}` : entry.time;
}

/** Interactive event card with movie metadata, synopsis toggle, and up to 96 showtimes. */
export function InteractiveEventCard({ card }: { card: EventCard }) {
  const [showAll, setShowAll] = useState(false);
  const [synopsisOpen, setSynopsisOpen] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const { sendPrompt } = useCardChatAction();

  const showtimes = card.showtimes ?? [];
  const visible = showAll ? showtimes : showtimes.slice(0, INITIAL_SHOWTIMES);
  const selectedShowtime =
    selectedIndex !== null && selectedIndex < showtimes.length ? showtimes[selectedIndex] : null;
  const ratingText = card.rating ? `Rated ${card.rating}` : null;
  const directorText = card.director ? `Dir. ${card.director}` : null;
  const cast = card.cast ?? [];

  const selectShowtimeInChat = () => {
    if (!selectedShowtime) return;
    const label = showtimeLabel(selectedShowtime);
    const datePart = card.date ? `, ${card.date}` : "";
    sendPrompt(
      `Book tickets for ${card.title} at ${card.venue} (${label}${datePart})`,
      `Select ${label}`,
    );
    setSelectedIndex(null);
  };

  return (
    <CardFrame label={card.title} compact>
      <FoundHead
        icon="ticket"
        kind="Event"
        title={card.title}
        sub={said(card.date, card.venue, card.runtime, ratingText, directorText)}
      />
      {cast.length > 0 && (
        <p className="m-0 -mt-1.5 text-meta text-ink-3 select-text">{cast.join(", ")}</p>
      )}
      {synopsisOpen && card.synopsis && (
        <p className="m-0 text-meta text-ink-2 select-text">{card.synopsis}</p>
      )}
      {showtimes.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 select-none">
          <div role="group" aria-label="Showtimes" className="contents">
            {visible.map((entry, index) => (
              <PickChip
                key={`${showtimeLabel(entry)}-${index}`}
                picked={selectedIndex === index}
                aria-label={showtimeLabel(entry)}
                onClick={() => setSelectedIndex(selectedIndex === index ? null : index)}
              >
                {entry.time}
                {entry.format && (
                  <span className="text-faint font-normal text-ink-3"> {entry.format}</span>
                )}
              </PickChip>
            ))}
          </div>
          {showtimes.length > INITIAL_SHOWTIMES && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-expanded={showAll}
              aria-label={showAll ? "Show fewer" : `Show all ${showtimes.length} showtimes`}
              onClick={() => setShowAll((current) => !current)}
            >
              {showAll ? "Show fewer" : `${showtimes.length - INITIAL_SHOWTIMES} more`}
            </Button>
          )}
        </div>
      )}
      <FoundFoot
        url={card.url}
        left={
          card.synopsis && (
            <FoldKey
              open={synopsisOpen}
              label={synopsisOpen ? "Hide synopsis" : "Synopsis"}
              onToggle={() => setSynopsisOpen((open) => !open)}
            >
              Synopsis
            </FoldKey>
          )
        }
      >
        {selectedShowtime?.booking_url && (
          <a
            href={selectedShowtime.booking_url}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "quiet", size: "sm" })}
          >
            Tickets
          </a>
        )}
        {selectedShowtime && (
          <Button type="button" variant="primary" size="sm" onClick={selectShowtimeInChat}>
            Select {showtimeLabel(selectedShowtime)}
          </Button>
        )}
      </FoundFoot>
    </CardFrame>
  );
}
