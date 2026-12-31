// Interactive place cards and inline SVG coordinate map for PlaceCards with PlaceDetail.
import { type PointerEvent, useRef, useState } from "react";
import type { GeoPoint, PlaceCard } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";
import { FoldKey, FoundFoot, FoundHead } from "./found-card";

interface MapBounds {
  centerLat: number;
  centerLng: number;
  latSpan: number;
  lngSpan: number;
}

interface DragOrigin {
  x: number;
  y: number;
  lat: number;
  lng: number;
}

const MIN_LAT_SPAN = 0.002;
const MAX_LAT_SPAN = 20;
const MIN_LNG_SPAN = 0.002;
const MAX_LNG_SPAN = 40;
const DEFAULT_LAT_SPAN = 0.014;
const DEFAULT_LNG_SPAN = 0.018;
const DINING_CATEGORY = /restaurant|dining|cafe|bar|bistro|bakery|brunch|dinner|sushi|pizza/i;

function initialBounds(places: readonly PlaceCard[]): MapBounds {
  const points: GeoPoint[] = [];
  for (const place of places) {
    const coords = place.detail?.coordinates;
    if (coords) points.push(coords);
  }
  const first = points[0];
  if (!first) {
    return { centerLat: 0, centerLng: 0, latSpan: DEFAULT_LAT_SPAN, lngSpan: DEFAULT_LNG_SPAN };
  }
  let minLat = first.lat;
  let maxLat = first.lat;
  let minLng = first.lng;
  let maxLng = first.lng;
  for (const pt of points) {
    if (pt.lat < minLat) minLat = pt.lat;
    if (pt.lat > maxLat) maxLat = pt.lat;
    if (pt.lng < minLng) minLng = pt.lng;
    if (pt.lng > maxLng) maxLng = pt.lng;
  }
  return {
    centerLat: (minLat + maxLat) / 2,
    centerLng: (minLng + maxLng) / 2,
    latSpan: Math.max((maxLat - minLat) * 1.65, DEFAULT_LAT_SPAN),
    lngSpan: Math.max((maxLng - minLng) * 1.65, DEFAULT_LNG_SPAN),
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function project(point: GeoPoint, view: MapBounds): { left: number; top: number } {
  const left = 50 + ((point.lng - view.centerLng) / view.lngSpan) * 100;
  const top = 50 - ((point.lat - view.centerLat) / view.latSpan) * 100;
  return { left: clamp(left, 6, 94), top: clamp(top, 10, 90) };
}

/** Shared coordinate map paired with a list of linked place cards. */
export function PlacesMapGroup({ places }: { places: readonly PlaceCard[] }) {
  const [selected, setSelected] = useState(0);
  const [view, setView] = useState<MapBounds>(() => initialBounds(places));
  const [drag, setDrag] = useState<DragOrigin | null>(null);
  /** The place under the hand, on the map or beside it: both show it. */
  const [over, setOver] = useState<number | null>(null);
  const lane = useRef<HTMLDivElement>(null);
  const { sendPrompt } = useCardChatAction();
  const pick = (index: number) => {
    setSelected(index);
    const card = lane.current?.children.item(index);
    if (card instanceof HTMLElement && lane.current && typeof lane.current.scrollTo === "function")
      lane.current.scrollTo({
        left: card.offsetLeft - lane.current.offsetLeft - 4,
        behavior: prefersReducedMotion() ? "auto" : "smooth",
      });
  };

  const activeIndex = selected < places.length ? selected : 0;

  const zoomBy = (factor: number) => {
    setView((current) => ({
      ...current,
      latSpan: clamp(current.latSpan * factor, MIN_LAT_SPAN, MAX_LAT_SPAN),
      lngSpan: clamp(current.lngSpan * factor, MIN_LNG_SPAN, MAX_LNG_SPAN),
    }));
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.target instanceof Element && event.target.closest("button")) return;
    setDrag({
      x: event.clientX,
      y: event.clientY,
      lat: view.centerLat,
      lng: view.centerLng,
    });
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const dx = (event.clientX - drag.x) / rect.width;
    const dy = (event.clientY - drag.y) / rect.height;
    setView((current) => ({
      ...current,
      centerLng: clamp(drag.lng - dx * current.lngSpan, -180, 180),
      centerLat: clamp(drag.lat + dy * current.latSpan, -85, 85),
    }));
  };

  const handlePointerUp = () => {
    if (drag) setDrag(null);
  };

  const searchArea = () => {
    const spanKm = Math.max(0.2, Number((view.latSpan * 111).toFixed(1)));
    const prompt =
      `Search places near ${view.centerLat.toFixed(4)}, ${view.centerLng.toFixed(4)} ` +
      `(${spanKm} km area)`;
    sendPrompt(prompt, "Search this area");
  };

  return (
    <div className="flex flex-col gap-2">
      <div
        role="group"
        aria-label="Places map"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        className={cn(
          "relative h-52 select-none overflow-hidden rounded-paper-2 bg-paper",
          drag ? "cursor-grabbing" : "cursor-grab",
        )}
      >
        <PlaceMapSvg />
        <div className="absolute top-2.5 left-1/2 z-10 -translate-x-1/2">
          <Button type="button" variant="quiet" size="sm" onClick={searchArea}>
            Search this area
          </Button>
        </div>
        <div className="absolute right-2.5 bottom-2.5 z-10 flex flex-col gap-1">
          <Button
            type="button"
            variant="quiet"
            size="icon-xs"
            aria-label="Zoom in"
            onClick={() => zoomBy(0.65)}
          >
            <Icon name="plus" size="xs" />
          </Button>
          <Button
            type="button"
            variant="quiet"
            size="icon-xs"
            aria-label="Zoom out"
            onClick={() => zoomBy(1.5)}
          >
            <Icon name="minus" size="xs" />
          </Button>
        </div>
        <span
          aria-hidden="true"
          className="pointer-events-none absolute bottom-2.5 left-2.5 rounded-[6px] border border-hair-2 bg-paper-2 px-2 py-0.5 font-mono text-faint text-ink-3"
        >
          {view.centerLat.toFixed(3)}, {view.centerLng.toFixed(3)}
        </span>
        {places.map((place, index) => {
          const coords = place.detail?.coordinates;
          if (!coords) return null;
          const pos = project(coords, view);
          const isSelected = index === activeIndex;
          return (
            <button
              key={`${place.name}-${index}`}
              type="button"
              data-raw="chip"
              aria-label={`Pin ${index + 1}: ${place.name}`}
              aria-pressed={isSelected}
              onClick={() => pick(index)}
              onPointerEnter={() => setOver(index)}
              onPointerLeave={() => setOver(null)}
              data-over={over === index || undefined}
              style={{ left: `${pos.left}%`, top: `${pos.top}%` }}
              className={cn(
                "absolute flex size-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full text-faint font-medium shadow-(--shadow-raise) transition-[scale] duration-150 ease-paper data-over:scale-[1.18] motion-reduce:transition-none",
                isSelected
                  ? "z-20 bg-ink text-paper-2 ring-2 ring-paper-2"
                  : "z-10 bg-paper-2 text-ink",
              )}
            >
              {index + 1}
            </button>
          );
        })}
      </div>
      {/* The places stand side by side under their map; a pin brings its own card into view. */}
      <div
        ref={lane}
        className="-mx-1 flex snap-x items-stretch gap-2.5 overflow-x-auto px-1 pt-0.5 pb-4 [scrollbar-width:none]"
      >
        {places.map((place, index) => (
          <div
            key={`${place.name}-${index}`}
            onPointerEnter={() => setOver(index)}
            onPointerLeave={() => setOver(null)}
            className={cn(
              "min-w-0 flex-none snap-start *:h-full [&_section]:h-full",
              places.length > 1 ? "w-[min(100%,380px)]" : "w-full",
            )}
          >
            <InteractivePlaceCard
              card={place}
              pinNumber={places.length > 1 ? index + 1 : undefined}
              selected={places.length > 1 && index === activeIndex}
              onSelect={() => setSelected(index)}
            />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Pure inline SVG street grid using Atlas theme tokens with zero remote tile fetches. */
function PlaceMapSvg() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 400 220"
      preserveAspectRatio="xMidYMid slice"
      className="block size-full"
    >
      <rect x="20" y="18" width="84" height="54" rx="6" className="fill-paper-3" />
      <rect x="276" y="128" width="96" height="68" rx="6" className="fill-paper-3" />
      <rect x="136" y="140" width="66" height="44" rx="6" className="fill-paper-3" />
      <path
        d="M0 78 L400 72 M0 144 L400 150 M118 0 L124 220 M246 0 L240 220"
        fill="none"
        strokeWidth="4"
        className="stroke-hair"
      />
      <path
        d="M0 36 L400 32 M0 112 L400 108 M0 186 L400 182 M56 0 L60 220 M184 0 L186 220 M318 0 L322 220"
        fill="none"
        strokeWidth="1.5"
        className="stroke-hair-2"
      />
    </svg>
  );
}

/** Rich interactive place card with address copy, hours disclosure, phone, and dining actions. */
export function InteractivePlaceCard({
  card,
  pinNumber,
  selected = false,
  onSelect,
}: {
  card: PlaceCard;
  pinNumber?: number | undefined;
  selected?: boolean | undefined;
  onSelect?: (() => void) | undefined;
}) {
  const [hoursOpen, setHoursOpen] = useState(false);
  const { sendPrompt, copyText } = useCardChatAction();
  const detail = card.detail;
  const address = detail?.address ?? null;
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  const hours = detail?.hours ?? [];
  const canCheckTables = DINING_CATEGORY.test(card.category);
  const telHref = detail?.phone ? `tel:${detail.phone.replace(/[^\d+]/g, "")}` : null;

  const openNow =
    detail?.open_now === true ? "Open now" : detail?.open_now === false ? "Closed" : null;

  return (
    <CardFrame label={card.name} compact>
      <div
        data-selected={selected ? "true" : undefined}
        onClick={(event) => {
          if (!onSelect) return;
          if (event.target instanceof Element && event.target.closest("button, a")) return;
          onSelect();
        }}
        className="flex h-full min-w-0 flex-col gap-2 after:pointer-events-none after:absolute after:inset-0 after:rounded-paper after:transition-shadow after:duration-150 data-selected:after:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      >
        <FoundHead
          icon="place"
          kind="Place"
          title={card.name}
          sub={said(
            openNow,
            card.category,
            detail?.address ?? card.location,
            rating,
            card.price_level,
            card.note,
          )}
          tag={
            pinNumber !== undefined && (
              <span
                aria-hidden="true"
                className={cn(
                  "grid size-6 place-items-center rounded-full text-faint font-medium transition-colors duration-150",
                  selected
                    ? "bg-ink text-paper-2"
                    : "text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]",
                )}
              >
                {pinNumber}
              </span>
            )
          }
        />
        {hoursOpen && hours.length > 0 && (
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-meta text-ink-2 select-text">
            {hours.map((line, index) => (
              <li key={`${line}-${index}`}>{line}</li>
            ))}
          </ul>
        )}
        <div className="mt-auto">
          <FoundFoot
            url={card.url}
            left={
              hours.length > 0 && (
                <FoldKey open={hoursOpen} onToggle={() => setHoursOpen((open) => !open)}>
                  Hours
                </FoldKey>
              )
            }
          >
            {address && (
              <Button
                type="button"
                variant="quiet"
                size="icon-sm"
                aria-label="Copy address"
                title="Copy address"
                onClick={() => copyText(address, "Address copied")}
              >
                <Icon name="copy" size="s" />
              </Button>
            )}
            {detail?.phone && telHref && (
              <a
                href={telHref}
                aria-label="Call"
                title={`Call ${detail.phone}`}
                className={buttonVariants({ variant: "quiet", size: "icon-sm" })}
              >
                <Icon name="phone" size="s" />
              </a>
            )}
            {canCheckTables && (
              <Button
                type="button"
                variant="quiet"
                size="sm"
                onClick={() =>
                  sendPrompt(
                    `Check live table availability at ${card.name} (${card.location})`,
                    "Check tables",
                  )
                }
              >
                Check tables
              </Button>
            )}
          </FoundFoot>
        </div>
      </div>
    </CardFrame>
  );
}
