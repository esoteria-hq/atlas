// Info cards under Atlas's reply in a chat: what its `show_info_cards` steps showed, in the
// order Atlas gave them. Plain cards without interactive sub-models stay compact rows with only
// an external Open link; cards with structured product, shipment, place, flight, hotel, dining,
// event, finance spend, or portfolio metadata render interactive controls that dispatch follow-up
// prompts into chat.
import { createContext, Fragment, use } from "react";
import type {
  FlightCard,
  HeadlineCard,
  HotelCard,
  InfoCard,
  PlaceCard,
  ProductCard,
  ReservationCard,
  ShipmentCard,
} from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { agoOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import type { ShownInfoCard } from "../../store/reply";
import { cn } from "../../lib/utils";
import { SideRow } from "../session/SideRow";
import { said } from "./card-chat-action";
import { FoundHead } from "./found-card";
import { InboxCleanupCard } from "./InboxCleanupCard";
import { InteractiveDiningCard } from "./InteractiveDiningCard";
import { InteractiveEventCard } from "./InteractiveEventCard";
import { InteractiveFinanceCard } from "./InteractiveFinanceCard";
import { InteractiveFlightCard } from "./InteractiveFlightCard";
import { HotelCompareBar, InteractiveHotelCard } from "./InteractiveHotelCard";
import { InteractivePlaceCard, PlacesMapGroup } from "./InteractivePlaceCard";
import { InteractivePortfolioCard } from "./InteractivePortfolioCard";
import { ProductCarousel } from "./ProductCard";
import { ShipmentCardView } from "./ShipmentCard";

type CardRun =
  | { kind: "products"; items: ProductCard[]; startIndex: number }
  | { kind: "places-map"; items: PlaceCard[]; startIndex: number }
  | { kind: "beside"; items: InfoCard[]; plain: boolean; startIndex: number }
  | { kind: "single"; card: InfoCard; index: number };

const isRichProduct = (card: InfoCard): card is ProductCard =>
  card.kind === "product" && card.rich != null;

const hasMapCoords = (card: InfoCard): card is PlaceCard =>
  card.kind === "place" && Boolean(card.detail?.coordinates);

const isRichHotel = (card: InfoCard): card is HotelCard =>
  card.kind === "hotel" && card.stay != null;

/** A card that only says what was found, with a link: several of a kind stand side by side. */
function isPlain(card: InfoCard): boolean {
  switch (card.kind) {
    case "headline":
      return true;
    case "product":
      return card.rich == null;
    case "place":
      return card.detail == null;
    case "flight":
      return card.fare == null && card.booking == null;
    case "hotel":
      return card.stay == null;
    case "reservation":
      return card.availability == null;
    case "shipment":
      return !card.tracking;
    case "event":
    case "finance_spend":
    case "inbox_cleanup":
    case "portfolio":
      return false;
  }
}

/** A plain card drawn as one of several side by side, its key at its foot. */
const Beside = createContext(false);

/** Kinds whose fuller cards stand side by side too: what the user picks one of. */
const STANDS_BESIDE: ReadonlySet<InfoCard["kind"]> = new Set([
  "place",
  "flight",
  "hotel",
  "reservation",
  "event",
  "shipment",
]);

function groupCardRuns(cards: readonly ShownInfoCard[]): CardRun[] {
  const runs: CardRun[] = [];
  for (const [index, entry] of cards.entries()) {
    const card = entry.card;
    if (isRichProduct(card)) {
      const prev = runs.at(-1);
      if (prev?.kind === "products") {
        prev.items.push(card);
      } else {
        runs.push({ kind: "products", items: [card], startIndex: index });
      }
      continue;
    }
    if (hasMapCoords(card)) {
      const prev = runs.at(-1);
      if (prev?.kind === "places-map") {
        prev.items.push(card);
      } else {
        runs.push({ kind: "places-map", items: [card], startIndex: index });
      }
      continue;
    }
    const plain = isPlain(card);
    if (plain || STANDS_BESIDE.has(card.kind)) {
      const prev = runs.at(-1);
      const joins = prev?.kind === "beside" && prev.items[0]?.kind === card.kind;
      if (joins && prev.plain === plain) prev.items.push(card);
      else runs.push({ kind: "beside", items: [card], plain, startIndex: index });
      continue;
    }
    runs.push({ kind: "single", card, index });
  }
  return runs;
}

export function InfoCards({
  cards,
  sessionId,
}: {
  cards: readonly ShownInfoCard[];
  sessionId?: string | null | undefined;
}) {
  const runs = groupCardRuns(cards);
  const richHotels = cards.map((entry) => entry.card).filter(isRichHotel);
  const firstRichHotelIndex =
    richHotels.length >= 2 ? cards.findIndex((entry) => isRichHotel(entry.card)) : -1;

  return runs.map((run) => {
    if (run.kind === "products") {
      return (
        <ProductCarousel
          key={`products-${run.startIndex}`}
          cards={run.items}
          sessionId={sessionId}
        />
      );
    }
    if (run.kind === "places-map") {
      return <PlacesMapGroup key={`map-${run.startIndex}`} places={run.items} />;
    }
    if (run.kind === "beside") {
      const { items, plain, startIndex } = run;
      const [first] = items;
      const compares = !plain && first?.kind === "hotel" && richHotels.length >= 2;
      return (
        <Fragment key={startIndex}>
          {compares && startIndex === firstRichHotelIndex && (
            <HotelCompareBar hotels={richHotels} />
          )}
          {items.length === 1 && first ? (
            renderCard(first)
          ) : (
            <Beside value>
              <SideRow level>
                {items.map((card, at) => (
                  <div key={at} className={plain ? "w-[248px]" : "w-[332px] max-w-full"}>
                    {renderCard(card)}
                  </div>
                ))}
              </SideRow>
            </Beside>
          )}
        </Fragment>
      );
    }
    return <Fragment key={run.index}>{renderCard(run.card)}</Fragment>;
  });
}

function renderCard(card: InfoCard) {
  switch (card.kind) {
    case "headline":
      return <Headline card={card} />;
    case "product":
      return <Product card={card} />;
    case "place":
      return card.detail != null ? <InteractivePlaceCard card={card} /> : <Place card={card} />;
    case "flight":
      return card.fare != null || card.booking != null ? (
        <InteractiveFlightCard card={card} />
      ) : (
        <Flight card={card} />
      );
    case "hotel":
      return card.stay != null ? <InteractiveHotelCard card={card} /> : <Hotel card={card} />;
    case "reservation":
      return card.availability != null ? (
        <InteractiveDiningCard card={card} />
      ) : (
        <Reservation card={card} />
      );
    case "event":
      return <InteractiveEventCard card={card} />;
    case "shipment":
      return card.tracking ? <ShipmentCardView card={card} /> : <Shipment card={card} />;
    case "inbox_cleanup":
      return <InboxCleanupCard card={card} />;
    case "finance_spend":
      return <InteractiveFinanceCard card={card} />;
    case "portfolio":
      return <InteractivePortfolioCard card={card} />;
  }
}

function Headline({ card }: { card: HeadlineCard }) {
  const now = useMinute();
  const when = card.published_at === null ? null : agoOf(card.published_at * 1000, now);
  return (
    <InfoRow
      icon="globe"
      kind="Headlines"
      title={card.title}
      sub={said(card.source, when, card.why)}
      url={card.url}
      action="Open"
    />
  );
}

function Product({ card }: { card: ProductCard }) {
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  return (
    <InfoRow
      icon="tag"
      kind="Product"
      title={card.name}
      sub={said(card.price, card.seller, rating, card.availability)}
      url={card.url}
      action="Open"
    />
  );
}

function Place({ card }: { card: PlaceCard }) {
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  return (
    <InfoRow
      icon="place"
      kind={card.category}
      title={card.name}
      sub={said(card.category, card.location, rating, card.price_level, card.note)}
      url={card.url}
      action="Open"
    />
  );
}

function Flight({ card }: { card: FlightCard }) {
  const times = card.arrival === null ? card.departure : `${card.departure} → ${card.arrival}`;
  return (
    <InfoRow
      icon="flight"
      kind="Flight"
      title={card.route}
      sub={said(card.airline, times, card.stops, card.price, card.confirmation)}
      url={card.url}
      action="Open"
    />
  );
}

function Hotel({ card }: { card: HotelCard }) {
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  return (
    <InfoRow
      icon="bed"
      kind="Hotel"
      title={card.name}
      sub={said(card.location, card.dates, card.price, rating, card.confirmation)}
      url={card.url}
      action="Open"
    />
  );
}

function Reservation({ card }: { card: ReservationCard }) {
  return (
    <InfoRow
      icon="table"
      kind={card.category ?? "Reservation"}
      title={card.venue}
      sub={said(card.when, card.party_size, card.location, card.confirmation)}
      url={card.url}
      action="Open"
    />
  );
}

function Shipment({ card }: { card: ShipmentCard }) {
  const arrival = card.arrival === null ? null : `arrives ${card.arrival}`;
  return (
    <InfoRow
      icon="parcel"
      kind="Shipment"
      title={card.item}
      sub={said(card.carrier, card.status, arrival)}
      url={card.url}
      action="Track package"
    />
  );
}

function InfoRow({
  icon,
  kind,
  title,
  sub,
  url,
  action,
}: {
  icon: IconName;
  kind: string;
  title: string;
  sub: string;
  url: string;
  action: string;
}) {
  const beside = use(Beside);
  return (
    <CardFrame label={title} compact>
      <div className={cn("flex min-w-0 gap-3", beside ? "flex-1 flex-col" : "items-center")}>
        <div className="min-w-0 flex-1">
          <FoundHead icon={icon} kind={kind} title={title} sub={sub || undefined} />
        </div>
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          className={buttonVariants({
            variant: "quiet",
            size: "sm",
            className: cn("flex-none select-none", beside && "self-start"),
          })}
        >
          {action}
        </a>
      </div>
    </CardFrame>
  );
}
