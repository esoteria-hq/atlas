// Rich interactive event and movie showtimes card with expandable synopsis and showtime chips.
import { useState } from "react";
import type { EventCard, EventShowtime } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";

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
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex min-w-0 items-start gap-2.5">
          <span
            aria-hidden="true"
            className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
          >
            <Icon name="cal" size="s" />
          </span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-faint text-ink-3">
              <span className="select-none">Event</span>
              {card.date && (
                <>
                  <span aria-hidden="true" className="select-none">
                    {" "}
                    ·{" "}
                  </span>
                  <span className="select-text">{card.date}</span>
                </>
              )}
            </span>
            <CardHeading>{card.title}</CardHeading>
            <CardSub>{said(card.venue, ratingText, card.runtime, directorText)}</CardSub>
            {cast.length > 0 && (
              <p className="m-0 text-faint text-ink-3 select-text">Cast: {cast.join(", ")}</p>
            )}
          </div>
        </div>

        {card.synopsis && (
          <div className="flex flex-col gap-1.5">
            <div className="select-none">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-expanded={synopsisOpen}
                onClick={() => setSynopsisOpen((open) => !open)}
              >
                {synopsisOpen ? "Hide synopsis" : "Synopsis"}
              </Button>
            </div>
            {synopsisOpen && (
              <p className="m-0 rounded-[10px] border border-hair-2 bg-paper px-3 py-2 text-meta text-ink-2 select-text">
                {card.synopsis}
              </p>
            )}
          </div>
        )}

        {showtimes.length > 0 && (
          <div className="flex flex-col gap-2">
            <div role="group" aria-label="Showtimes" className="flex flex-wrap gap-1.5 select-none">
              {visible.map((entry, index) => {
                const label = showtimeLabel(entry);
                const isSelected = selectedIndex === index;
                return (
                  <button
                    key={`${label}-${index}`}
                    type="button"
                    data-raw="chip"
                    aria-pressed={isSelected}
                    onClick={() => setSelectedIndex(isSelected ? null : index)}
                    className={cn(
                      "rounded-[10px] border px-2.5 py-1 text-faint font-medium tabular-nums transition-colors",
                      isSelected
                        ? "border-ink bg-ink text-paper"
                        : "border-hair bg-paper text-ink hover:bg-paper-3",
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>

            {showtimes.length > INITIAL_SHOWTIMES && (
              <div className="select-none">
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  aria-expanded={showAll}
                  onClick={() => setShowAll((current) => !current)}
                >
                  {showAll ? "Show fewer" : `Show all ${showtimes.length} showtimes`}
                </Button>
              </div>
            )}

            {selectedShowtime && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-hair bg-paper px-3 py-2">
                <span className="text-faint text-ink-2 select-text">
                  {said(card.venue, showtimeLabel(selectedShowtime), card.date)}
                </span>
                <div className="flex flex-wrap items-center gap-1.5 select-none">
                  <Button type="button" variant="primary" size="sm" onClick={selectShowtimeInChat}>
                    Select {showtimeLabel(selectedShowtime)}
                  </Button>
                  {selectedShowtime.booking_url && (
                    <a
                      href={selectedShowtime.booking_url}
                      target="_blank"
                      rel="noreferrer"
                      className={buttonVariants({ variant: "quiet", size: "sm" })}
                    >
                      Tickets
                    </a>
                  )}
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
