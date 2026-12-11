// Info cards under Atlas's reply in a chat: a headline, a product and a
// shipment Atlas found, each in the card frame with its words and Open (Track package for a
// shipment) to the page it came from, which main opens in the user's browser. Nothing to
// approve. They come live with the step's `tool.complete`, and a reopened chat reads them from
// the stored reply.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  HeadlineCard,
  PlaceCard,
  ProductCard,
  ShipmentCard,
} from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const NEWS_PAGE = "https://techcrunch.com/2026/11/03/acme-series-c/";
const PRODUCT_PAGE = "https://www.amazon.com/dp/B07Z8WBQXZ";
const PLACE_PAGE = "https://tartinebakery.com/san-francisco/bakery";
const TRACKING_PAGE = "https://www.ups.com/track?tracknum=1Z999AA10123456784";

const headline = (publishedAt: number | null): HeadlineCard => ({
  kind: "headline",
  title: "Acme raises $40M Series C",
  source: "TechCrunch",
  url: NEWS_PAGE,
  published_at: publishedAt,
  why: "Acme is in your pipeline ($22,500)",
});
const PRODUCT: ProductCard = {
  kind: "product",
  name: "Jabra Evolve2 65 headset",
  price: "$219.00",
  seller: "Amazon",
  url: PRODUCT_PAGE,
  rating: 4.6,
  availability: "in stock",
};
const PLACE: PlaceCard = {
  kind: "place",
  name: "Tartine Bakery",
  category: "Cafe",
  location: "Mission District, San Francisco",
  url: PLACE_PAGE,
  rating: 4.7,
  price_level: "$$",
  note: "Open until 5 PM",
};
const SHIPMENT: ShipmentCard = {
  kind: "shipment",
  item: "Demo kit to Dana at Acme",
  carrier: "UPS",
  status: "Out for delivery",
  url: TRACKING_PAGE,
  arrival: "today by 7 PM",
};
const ANSWER = "Acme raised a Series C, and Dana's demo kit arrives today.";

// A label's minute clock lags by under a minute: half an hour more keeps "2 hours ago".
const twoAndAHalfHoursAgo = () => Date.now() / 1000 - 2.5 * 3600;
const card = (name: string) => screen.getByRole("region", { name });

function opensInBrowser(link: HTMLElement, page: string) {
  expect(link).toHaveAttribute("href", page);
  expect(link).toHaveAttribute("target", "_blank");
}

describe("info cards", () => {
  it("shows a headline, a product and a shipment under the reply's words", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Any news on Acme, and where's Dana's demo kit?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.showInfoCards("show", [headline(twoAndAHalfHoursAgo()), PRODUCT, PLACE, SHIPMENT], {
        quiet: true,
      });
      run.complete(ANSWER);
    });

    const news = card("Acme raises $40M Series C");
    expect(news).toHaveTextContent(/^Headlines/);
    expect(within(news).getByRole("heading")).toHaveTextContent("Acme raises $40M Series C");
    expect(news).toHaveTextContent("TechCrunch · 2 hours ago · Acme is in your pipeline ($22,500)");
    opensInBrowser(within(news).getByRole("link", { name: "Open" }), NEWS_PAGE);

    const product = card("Jabra Evolve2 65 headset");
    expect(within(product).getByRole("heading")).toHaveTextContent("Jabra Evolve2 65 headset");
    expect(product).toHaveTextContent("$219.00 · Amazon · Rated 4.6 · in stock");
    opensInBrowser(within(product).getByRole("link", { name: "Open" }), PRODUCT_PAGE);

    const place = card("Tartine Bakery");
    expect(place).toHaveTextContent(/^Cafe/);
    expect(within(place).getByRole("heading")).toHaveTextContent("Tartine Bakery");
    expect(place).toHaveTextContent(
      "Mission District, San Francisco · Rated 4.7 · $$ · Open until 5 PM",
    );
    opensInBrowser(within(place).getByRole("link", { name: "Open" }), PLACE_PAGE);

    const shipment = card("Demo kit to Dana at Acme");
    expect(shipment).toHaveTextContent(/^Shipment/);
    expect(within(shipment).getByRole("heading")).toHaveTextContent("Demo kit to Dana at Acme");
    expect(shipment).toHaveTextContent("UPS · Out for delivery · arrives today by 7 PM");
    opensInBrowser(within(shipment).getByRole("link", { name: "Track package" }), TRACKING_PAGE);

    for (const each of [news, product, place, shipment])
      expect(within(each).queryByRole("button")).not.toBeInTheDocument();
    const words = within(sessionLog()).getByText(ANSWER);
    expect(words.compareDocumentPosition(news) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(news.compareDocumentPosition(product) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(product.compareDocumentPosition(place) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(place.compareDocumentPosition(shipment) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says only what Atlas read: no time, reason, rating or stock it didn't give", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Any news on Acme?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.showInfoCards("show", [
        { ...headline(null), why: null },
        { ...PRODUCT, rating: null, availability: null },
        { ...PLACE, rating: null, price_level: null, note: null },
        { ...SHIPMENT, arrival: null },
      ]);
      run.complete("Here's what I found.");
    });

    expect(card("Acme raises $40M Series C")).toHaveTextContent(/TechCrunchOpen$/);
    expect(card("Jabra Evolve2 65 headset")).toHaveTextContent(/\$219\.00 · AmazonOpen$/);
    expect(card("Tartine Bakery")).toHaveTextContent(/Mission District, San FranciscoOpen$/);
    expect(card("Demo kit to Dana at Acme")).toHaveTextContent(
      /UPS · Out for deliveryTrack package$/,
    );
  });

  it("a reopened chat shows the cards its reply showed", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "Where's Dana's demo kit?"],
      [
        "atlas",
        "It arrives today.",
        [
          {
            kind: "info_cards",
            tool_call_id: "show",
            cards: [SHIPMENT],
            at: 1_793_685_600,
          },
          { kind: "text", text: "It arrives today." },
        ],
      ],
    ]);
    await openSessionPage(engine);
    await openFromRail("Where's Dana's demo kit?");

    const shipment = await screen.findByRole("region", { name: "Demo kit to Dana at Acme" });
    expect(shipment).toHaveTextContent("UPS · Out for delivery · arrives today by 7 PM");
    opensInBrowser(within(shipment).getByRole("link", { name: "Track package" }), TRACKING_PAGE);
  });
});
