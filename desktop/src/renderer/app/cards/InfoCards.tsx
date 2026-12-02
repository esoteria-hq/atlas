// Info cards under Atlas's reply in a chat (GLOSSARY: Info card): what its `show_info_cards`
// steps showed, in the order Atlas gave them, each top line ending in when Atlas showed it. A
// headline ("Headlines", the title, "{source} · {when} · {why}", Open), a product ("Product", a
// picture tile, the name, "{price} · {seller} · Rated {rating} · {availability}", Open) and a shipment
// ("Shipment", the item, "{carrier} · {status} · arrives {arrival}", Track package). Only what the engine said: a missing part is left out, and a
// headline's pipeline worth is in the engine's `why`. Nothing to approve; Open goes to the page
// the card came from, which main sends to the user's browser (`main/window-guards.ts`). The
// product's tile is an icon: the renderer never loads a picture from the web.
import type { HeadlineCard, ProductCard, ShipmentCard } from "../../../contract/generated";
import { CardFoot, CardFrame, CardHead, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { agoOf } from "../../lib/time";
import type { ShownInfoCard } from "../../store/reply";

export function InfoCards({ cards }: { cards: readonly ShownInfoCard[] }) {
  return cards.map(({ card }, index) => {
    switch (card.kind) {
      case "headline":
        return <Headline key={index} card={card} />;
      case "product":
        return <Product key={index} card={card} />;
      case "shipment":
        return <Shipment key={index} card={card} />;
    }
  });
}

function Headline({ card }: { card: HeadlineCard }) {
  const when = card.published_at === null ? null : agoOf(card.published_at * 1000);
  return (
    <CardFrame label={card.title}>
      <CardHead icon="globe" kind="Headlines" />
      <CardHeading>{card.title}</CardHeading>
      <CardSub>{said(card.source, when, card.why)}</CardSub>
      <OpenPage url={card.url}>Open</OpenPage>
    </CardFrame>
  );
}

function Product({ card }: { card: ProductCard }) {
  // In words: a typed star is the emoji rule's (Fable 2026-11-13).
  const rating = card.rating === null ? null : `Rated ${card.rating}`;
  return (
    <CardFrame label={card.name}>
      <CardHead icon="finance" kind="Product" />
      <div className="flex min-w-0 items-center gap-3">
        <span
          aria-hidden="true"
          className="grid size-16 flex-none place-items-center rounded-inset bg-paper text-ink-3"
        >
          <Icon name="finance" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <CardHeading>{card.name}</CardHeading>
          <CardSub>{said(card.price, card.seller, rating, card.availability)}</CardSub>
        </div>
      </div>
      <OpenPage url={card.url}>Open</OpenPage>
    </CardFrame>
  );
}

function Shipment({ card }: { card: ShipmentCard }) {
  const arrival = card.arrival === null ? null : `arrives ${card.arrival}`;
  return (
    <CardFrame label={card.item}>
      <CardHead icon="layers" kind="Shipment" />
      <CardHeading>{card.item}</CardHeading>
      <CardSub>{said(card.carrier, card.status, arrival)}</CardSub>
      <OpenPage url={card.url}>Track package</OpenPage>
    </CardFrame>
  );
}

/** The card's one key: a link to its page, which main opens in the user's browser. */
function OpenPage({ url, children }: { url: string; children: string }) {
  return (
    <CardFoot>
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        className={buttonVariants({ variant: "quiet", size: "sm" })}
      >
        {children}
      </a>
    </CardFoot>
  );
}

/** The parts the engine gave, on one line. */
const said = (...parts: (string | null)[]) => parts.filter(Boolean).join(" · ");
