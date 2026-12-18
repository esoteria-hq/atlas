// Rich interactive hotel card with stay totals, CSP-safe photo lightbox, compare, and rebooking.
import { useState } from "react";
import type { HotelCard } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { isDataImageUrl, said, useCardChatAction } from "./card-chat-action";

function formatTotalPrice(totalPrice: string): string {
  return /\btotal\b/i.test(totalPrice) ? totalPrice : `${totalPrice} total`;
}

function formatRebookLabel(savings: string): string {
  return /^save\b/i.test(savings.trim())
    ? `Atomic rebook (${savings})`
    : `Atomic rebook (save ${savings})`;
}

/** Interactive hotel card rendered when structured HotelStay metadata is present. */
export function InteractiveHotelCard({ card }: { card: HotelCard }) {
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const { sendPrompt } = useCardChatAction();
  const stay = card.stay;
  const photos = stay?.photos ?? [];
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  const nightsLabel = stay ? `${stay.nights} ${stay.nights === 1 ? "night" : "nights"}` : null;

  const currentPhoto = lightboxIndex !== null ? (photos[lightboxIndex] ?? null) : null;

  const stepPhoto = (delta: number) => {
    if (photos.length === 0) return;
    setLightboxIndex((current) => ((current ?? 0) + delta + photos.length) % photos.length);
  };

  const triggerAtomicRebook = () => {
    if (!stay?.rebook_savings) return;
    sendPrompt(
      `Atomic swap-on-confirm rebook for ${card.name} (${card.dates}, ${stay.total_price}, ` +
        `${stay.rebook_savings}): lock the new stay before cancelling the existing reservation.`,
      "Atomic rebook",
    );
  };

  return (
    <CardFrame label={card.name} compact>
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex min-w-0 items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-2.5">
            <span
              aria-hidden="true"
              className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
            >
              <Icon name="home" size="s" />
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-faint text-ink-3 select-none">Hotel</span>
                {stay?.cancellation && (
                  <span className="rounded-full border border-hair bg-paper px-2 py-px text-faint text-ink-2 select-none">
                    {stay.cancellation}
                  </span>
                )}
              </div>
              <CardHeading>{card.name}</CardHeading>
              <CardSub>
                {said(card.location, card.dates, card.price, rating, card.confirmation)}
              </CardSub>
            </div>
          </div>
          {stay && (
            <div className="flex flex-none flex-col items-end gap-0.5 text-right">
              <span className="text-title font-medium text-ink tabular-nums select-text">
                {formatTotalPrice(stay.total_price)}
              </span>
              {nightsLabel && (
                <span className="text-faint text-ink-3 tabular-nums select-text">
                  {nightsLabel}
                </span>
              )}
            </div>
          )}
        </div>

        {photos.length > 0 && (
          <div className="flex gap-2 overflow-x-auto pb-0.5 select-none">
            {photos.map((photo, index) => {
              const isImage = isDataImageUrl(photo);
              const label = isImage ? `${card.name} view ${index + 1}` : photo;
              return (
                <button
                  key={`${index}-${photo.slice(0, 24)}`}
                  type="button"
                  data-raw="tile"
                  aria-label={`View photo ${index + 1}: ${label}`}
                  onClick={() => setLightboxIndex(index)}
                  className="flex h-14 w-28 flex-none flex-col justify-between overflow-hidden rounded-[6px] border border-hair bg-paper p-2 text-left transition-colors hover:bg-paper-3"
                >
                  {isImage ? (
                    <img src={photo} alt={label} className="size-full rounded-[4px] object-cover" />
                  ) : (
                    <>
                      <span className="font-mono text-label text-ink-3 tabular-nums">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="truncate text-faint text-ink-2">{photo}</span>
                    </>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {lightboxIndex !== null && currentPhoto !== null && (
          <div
            role="dialog"
            aria-label={`${card.name} photos`}
            className="flex flex-col gap-2 rounded-[10px] border border-hair bg-paper p-3"
          >
            <div className="flex items-center justify-between gap-2 select-none">
              <span className="text-faint font-medium text-ink-2 tabular-nums">
                Photo {lightboxIndex + 1} of {photos.length}
              </span>
              <Button
                type="button"
                variant="quiet"
                size="sm"
                onClick={() => setLightboxIndex(null)}
              >
                Close
              </Button>
            </div>
            {isDataImageUrl(currentPhoto) ? (
              <img
                src={currentPhoto}
                alt={`${card.name} view ${lightboxIndex + 1}`}
                className="max-h-56 w-full rounded-[6px] border border-hair-2 object-cover select-none"
              />
            ) : (
              <div className="flex min-h-24 flex-col justify-between rounded-[6px] border border-hair-2 bg-paper-2 p-3">
                <span className="font-mono text-label text-ink-3 select-none">
                  Architectural preview
                </span>
                <p className="m-0 text-body font-medium text-ink select-text">{currentPhoto}</p>
              </div>
            )}
            {photos.length > 1 && (
              <div className="flex items-center justify-end gap-1.5 select-none">
                <Button type="button" variant="quiet" size="sm" onClick={() => stepPhoto(-1)}>
                  Previous
                </Button>
                <Button type="button" variant="quiet" size="sm" onClick={() => stepPhoto(1)}>
                  Next
                </Button>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 select-none">
          {stay?.rebook_savings && (
            <Button type="button" variant="primary" size="sm" onClick={triggerAtomicRebook}>
              {formatRebookLabel(stay.rebook_savings)}
            </Button>
          )}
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

/** Side-by-side comparison toggle and table for 2 to 3 rich hotel cards in a batch. */
export function HotelCompareBar({ hotels }: { hotels: readonly HotelCard[] }) {
  const [open, setOpen] = useState(false);
  const compared = hotels.slice(0, 3);
  if (compared.length < 2) return null;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 select-none">
        <span className="text-faint text-ink-3">{compared.length} stays ready to compare</span>
        <Button
          type="button"
          variant="quiet"
          size="sm"
          aria-expanded={open}
          onClick={() => setOpen((current) => !current)}
        >
          Compare ({compared.length})
        </Button>
      </div>
      {open && (
        <section
          aria-label="Hotel comparison"
          className="overflow-x-auto rounded-[14px] border border-hair bg-paper-2 p-3"
        >
          <table className="w-full border-collapse text-left text-meta">
            <thead>
              <tr className="border-b border-hair-2">
                <th className="py-1.5 pr-3 text-faint font-medium text-ink-3 select-none">Stay</th>
                {compared.map((hotel, index) => (
                  <th
                    key={`${hotel.name}-${index}`}
                    className="py-1.5 pr-3 font-medium text-ink select-text"
                  >
                    {hotel.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-hair-2 text-ink-2">
              <tr>
                <td className="py-1.5 pr-3 text-faint text-ink-3 select-none">Total price</td>
                {compared.map((hotel, index) => (
                  <td
                    key={`total-${hotel.name}-${index}`}
                    className="py-1.5 pr-3 font-medium text-ink tabular-nums select-text"
                  >
                    {hotel.stay?.total_price ?? hotel.price ?? "Not listed"}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-1.5 pr-3 text-faint text-ink-3 select-none">Nights</td>
                {compared.map((hotel, index) => (
                  <td
                    key={`nights-${hotel.name}-${index}`}
                    className="py-1.5 pr-3 tabular-nums select-text"
                  >
                    {hotel.stay ? String(hotel.stay.nights) : "Not listed"}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-1.5 pr-3 text-faint text-ink-3 select-none">Rating</td>
                {compared.map((hotel, index) => (
                  <td key={`rating-${hotel.name}-${index}`} className="py-1.5 pr-3 select-text">
                    {hotel.rating === null ? "Not listed" : `Rated ${hotel.rating}`}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-1.5 pr-3 text-faint text-ink-3 select-none">Cancellation</td>
                {compared.map((hotel, index) => (
                  <td key={`cancel-${hotel.name}-${index}`} className="py-1.5 pr-3 select-text">
                    {hotel.stay?.cancellation ?? "Check policy"}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-1.5 pr-3 text-faint text-ink-3 select-none">Location</td>
                {compared.map((hotel, index) => (
                  <td key={`loc-${hotel.name}-${index}`} className="py-1.5 pr-3 select-text">
                    {hotel.location}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
