// Info cards under Atlas's reply in a chat: what its `show_info_cards` steps showed, in the
// order Atlas gave them. A headline ("Headlines"), a product ("Product"), a place (its category),
// a flight ("Flight"), a hotel ("Hotel"), a reservation (its category or "Reservation"), an
// event ("Event"), and a shipment ("Shipment"). Only what the engine said: a missing part is left
// out, and a headline's pipeline worth is in the engine's `why`. Nothing to approve; Open goes to
// the page the card came from, which main sends to the user's browser (`main/window-guards.ts`).
// Each tile is an icon: the renderer never loads a picture from the web.
import type { ReactNode } from "react";
import type {
  EventCard,
  FlightCard,
  HeadlineCard,
  HotelCard,
  PlaceCard,
  ProductCard,
  ReservationCard,
  ShipmentCard,
} from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon, type IconName } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { agoOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import type { ShownInfoCard } from "../../store/reply";
import { ProductCarousel } from "./ProductCard";
import { ShipmentCardView } from "./ShipmentCard";

export function InfoCards({
  cards,
  sessionId,
}: {
  cards: readonly ShownInfoCard[];
  sessionId?: string | null | undefined;
}) {
  const nodes: ReactNode[] = [];
  let index = 0;
  while (index < cards.length) {
    const current = cards[index];
    if (!current) break;
    const { card } = current;
    if (card.kind === "product" && card.rich) {
      const start = index;
      const run: ProductCard[] = [card];
      index += 1;
      while (index < cards.length) {
        const nextCard = cards[index]?.card;
        if (nextCard?.kind === "product" && nextCard.rich) {
          run.push(nextCard);
          index += 1;
        } else {
          break;
        }
      }
      nodes.push(<ProductCarousel key={`products-${start}`} cards={run} sessionId={sessionId} />);
      continue;
    }
    switch (card.kind) {
      case "headline":
        nodes.push(<Headline key={index} card={card} />);
        break;
      case "product":
        nodes.push(<Product key={index} card={card} />);
        break;
      case "place":
        nodes.push(<Place key={index} card={card} />);
        break;
      case "flight":
        nodes.push(<Flight key={index} card={card} />);
        break;
      case "hotel":
        nodes.push(<Hotel key={index} card={card} />);
        break;
      case "reservation":
        nodes.push(<Reservation key={index} card={card} />);
        break;
      case "event":
        nodes.push(<Event key={index} card={card} />);
        break;
      case "shipment":
        nodes.push(
          card.tracking ? (
            <ShipmentCardView key={index} card={card} />
          ) : (
            <Shipment key={index} card={card} />
          ),
        );
        break;
    }
    index += 1;
  }
  return nodes;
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
      icon="finance"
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
      icon="pin"
      kind={card.category}
      title={card.name}
      sub={said(card.location, rating, card.price_level, card.note)}
      url={card.url}
      action="Open"
    />
  );
}

function Flight({ card }: { card: FlightCard }) {
  const times = card.arrival === null ? card.departure : `${card.departure} → ${card.arrival}`;
  return (
    <InfoRow
      icon="sales"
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
      icon="home"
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
      icon="cal"
      kind={card.category ?? "Reservation"}
      title={card.venue}
      sub={said(card.when, card.party_size, card.location, card.confirmation)}
      url={card.url}
      action="Open"
    />
  );
}

function Event({ card }: { card: EventCard }) {
  const showtimes =
    card.showtimes && card.showtimes.length > 0
      ? card.showtimes
          .slice(0, 3)
          .map((entry) => entry.time)
          .join(", ")
      : null;
  return (
    <InfoRow
      icon="cal"
      kind="Event"
      title={card.title}
      sub={said(
        card.venue,
        card.date ?? null,
        card.rating ?? null,
        card.runtime ?? null,
        showtimes,
      )}
      url={card.url}
      action="Open"
    />
  );
}

function Shipment({ card }: { card: ShipmentCard }) {
  const arrival = card.arrival === null ? null : `arrives ${card.arrival}`;
  return (
    <InfoRow
      icon="layers"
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
  return (
    <CardFrame label={title} compact>
      <div className="flex min-w-0 items-center gap-3">
        <span
          aria-hidden="true"
          className="grid size-10 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2"
        >
          <Icon name={icon} size="s" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="text-faint text-ink-3">{kind}</span>
          <CardHeading>{title}</CardHeading>
          {sub && <CardSub>{sub}</CardSub>}
        </div>
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          className={buttonVariants({ variant: "quiet", size: "sm", className: "flex-none" })}
        >
          {action}
        </a>
      </div>
    </CardFrame>
  );
}

const said = (...parts: (string | null)[]) => parts.filter(Boolean).join(" · ");
