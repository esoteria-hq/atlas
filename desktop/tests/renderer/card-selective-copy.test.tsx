// Selective text selection contract for CardFrame, InfoCards, interactive cards,
// and CanvasFrameBars.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  EventCard,
  FinanceSpendCard,
  FlightCard,
  HotelCard,
  PlaceCard,
  PortfolioCard,
  ProductCard,
  ReservationCard,
  ShipmentCard,
} from "../../src/contract/generated";
import { InfoCards } from "../../src/renderer/app/cards/InfoCards";
import { InteractiveDiningCard } from "../../src/renderer/app/cards/InteractiveDiningCard";
import { InteractiveEventCard } from "../../src/renderer/app/cards/InteractiveEventCard";
import { InteractiveFinanceCard } from "../../src/renderer/app/cards/InteractiveFinanceCard";
import { InteractiveFlightCard } from "../../src/renderer/app/cards/InteractiveFlightCard";
import { InteractiveHotelCard } from "../../src/renderer/app/cards/InteractiveHotelCard";
import { InteractivePlaceCard } from "../../src/renderer/app/cards/InteractivePlaceCard";
import { InteractivePortfolioCard } from "../../src/renderer/app/cards/InteractivePortfolioCard";
import { ProductCarousel, ProductRichCard } from "../../src/renderer/app/cards/ProductCard";
import { ShipmentCardView } from "../../src/renderer/app/cards/ShipmentCard";
import {
  ActionGuard,
  FeedbackBar,
  LinkGuard,
  RoutineGuard,
  RoutineStrip,
  UpdateBanner,
} from "../../src/renderer/app/files/CanvasFrameBars";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardProblem,
  CardRuleBox,
  CardSub,
  CardYourMove,
} from "../../src/renderer/components/card-frame";
import { Button } from "../../src/renderer/components/ui/button";

afterEach(cleanup);

function effectiveSelection(element: Element | null): "text" | "none" | null {
  let current: Element | null = element;
  while (current) {
    const hasText = current.classList.contains("select-text");
    const hasNone = current.classList.contains("select-none");
    if (hasText && hasNone) {
      throw new Error(`Element has both select-text and select-none: ${current.outerHTML}`);
    }
    if (hasText) return "text";
    if (hasNone) return "none";
    current = current.parentElement;
  }
  return null;
}

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("CardFrame selective text selection", () => {
  it("marks header, footer, rule label, and your-move badge select-none while data stays select-text", () => {
    render(
      <CardFrame label="Approve wire transfer">
        <CardHead icon="finance" source="Mercury" kind="Transfer" />
        <CardHeading>Approve wire transfer</CardHeading>
        <CardSub>$12,500.00 to Acme Industrial LLC</CardSub>
        <CardRuleBox label="Ask first rule">Require approval above $10,000</CardRuleBox>
        <CardYourMove>Confirm the invoice number before approving.</CardYourMove>
        <CardProblem>Transfer could not be submitted.</CardProblem>
        <CardFoot>
          <Button type="button" variant="quiet" size="sm">
            Deny
          </Button>
          <Button type="button" variant="primary" size="sm">
            Approve
          </Button>
        </CardFoot>
      </CardFrame>,
    );

    const card = screen.getByRole("region", { name: "Approve wire transfer" });
    const top = card.querySelector("[data-card-top]");
    expect(top).not.toBeNull();
    expect(top).toHaveClass("select-none");
    expect(effectiveSelection(within(card).getByText("Mercury · Transfer"))).toBe("none");

    expect(within(card).getByRole("heading", { name: "Approve wire transfer" })).toHaveClass(
      "select-text",
    );
    expect(within(card).getByText("$12,500.00 to Acme Industrial LLC")).toHaveClass("select-text");

    expect(within(card).getByText("Ask first rule")).toHaveClass("select-none");
    expect(effectiveSelection(within(card).getByText("Require approval above $10,000"))).toBe(
      "text",
    );

    expect(within(card).getByText("Your move")).toHaveClass("select-none");
    expect(
      effectiveSelection(within(card).getByText("Confirm the invoice number before approving.")),
    ).toBe("text");

    expect(within(card).getByRole("alert")).toHaveClass("select-text");

    expect(effectiveSelection(within(card).getByRole("button", { name: "Approve" }))).toBe("none");
    expect(effectiveSelection(within(card).getByRole("button", { name: "Deny" }))).toBe("none");
  });

  it("marks SettledCard header row select-none while keeping settled detail select-text", () => {
    render(
      <CardFrame
        label="Move Acme to Negotiation"
        settled={{
          icon: "sales",
          source: "Salesforce",
          outcome: "Allowed once",
          tone: "success",
          detail: "Move Acme to Negotiation ($48,000)",
        }}
      >
        <CardHeading>Move Acme to Negotiation</CardHeading>
      </CardFrame>,
    );

    const card = screen.getByRole("region", { name: "Move Acme to Negotiation" });
    expect(effectiveSelection(within(card).getByText("Salesforce"))).toBe("none");
    expect(effectiveSelection(within(card).getByText("Allowed once"))).toBe("none");
    expect(effectiveSelection(within(card).getByRole("button", { name: "Show the card" }))).toBe(
      "none",
    );

    const detail = within(card).getByText("Move Acme to Negotiation ($48,000)");
    expect(detail).toHaveClass("select-text");
    expect(effectiveSelection(detail)).toBe("text");
  });
});

describe("InfoCards and interactive cards selective text selection", () => {
  it("puts select-text on ProductRichCard name/price/seller and select-none on chrome and carousel controls", () => {
    const product: ProductCard = {
      kind: "product",
      name: "Breville Bambino Plus",
      seller: "Breville",
      price: "$399.95",
      url: "https://breville.example/bambino-plus",
      rating: 4.8,
      availability: "In stock",
      rich: {
        original_price: "$499.95",
        savings_label: "Save $100",
        badge: "Top pick",
        in_stock: true,
        variants: [
          { label: "Brushed Steel", price: "$399.95", url: "https://breville.example/steel" },
          { label: "Matte Black", price: "$429.95", url: "https://breville.example/black" },
        ],
      },
    };
    const secondProduct: ProductCard = {
      ...product,
      name: "Fellow Ode Gen 2",
      seller: "Fellow",
      price: "$345.00",
      url: "https://fellow.example/ode",
      rich: { in_stock: true },
    };

    renderWithQuery(<ProductCarousel cards={[product, secondProduct]} />);

    expect(effectiveSelection(screen.getByRole("heading", { name: "Breville Bambino Plus" }))).toBe(
      "text",
    );
    expect(effectiveSelection(screen.getByText("$399.95"))).toBe("text");
    expect(effectiveSelection(screen.getByText("Breville"))).toBe("text");

    expect(
      effectiveSelection(screen.getAllByRole("button", { name: "Add to cart" })[0] ?? null),
    ).toBe("none");
    expect(
      effectiveSelection(screen.getAllByRole("button", { name: "Notify me" })[0] ?? null),
    ).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Previous product" }))).toBe(
      "none",
    );
    expect(effectiveSelection(screen.getByRole("button", { name: "Next product" }))).toBe("none");
    expect(effectiveSelection(screen.getByText("1 of 2 products"))).toBe("none");
    expect(effectiveSelection(screen.getAllByText("Top pick")[0] ?? null)).toBe("none");
    expect(
      effectiveSelection(screen.getAllByRole("button", { name: "Brushed Steel" })[0] ?? null),
    ).toBe("none");
  });

  it("puts select-text on ShipmentCard order number, carrier, and item while keeping chrome select-none", () => {
    const shipment: ShipmentCard = {
      kind: "shipment",
      item: "Sony WH-1000XM5 Headphones",
      carrier: "UPS",
      status: "Out for delivery",
      arrival: "Today by 7:00 PM",
      url: "https://ups.example/track/1Z999AA10123456784",
      tracking: {
        merchant: "Amazon",
        order_number: "1Z999AA10123456784",
        stage: "out_for_delivery",
        latest_scan: "Loaded on delivery vehicle, Oakland CA",
        previous_updates: ["Arrived at Oakland facility"],
      },
    };

    render(<ShipmentCardView card={shipment} />);

    expect(effectiveSelection(screen.getByRole("heading", { name: shipment.item }))).toBe("text");
    expect(effectiveSelection(screen.getByText("Order #1Z999AA10123456784"))).toBe("text");
    expect(effectiveSelection(screen.getByText(/UPS · Out for delivery/))).toBe("text");
    expect(effectiveSelection(screen.getByText("Loaded on delivery vehicle, Oakland CA"))).toBe(
      "text",
    );

    expect(effectiveSelection(screen.getByRole("link", { name: "Track package" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("group", { name: "Delivery progress" }))).toBe(
      "none",
    );
  });

  it("puts select-text on InteractiveFlightCard route, ref, airline, and price while keeping actions select-none", () => {
    const flight: FlightCard = {
      kind: "flight",
      route: "SFO to JFK",
      airline: "United UA 875",
      departure: "Thu Dec 17, 8:15 AM",
      arrival: "4:48 PM",
      stops: "Nonstop",
      price: "$342",
      confirmation: "Conf #ATL84K",
      url: "https://united.example/",
      fare: {
        summary: "Main Cabin",
        carry_on: "1 carry-on included",
        void_window: "24h free void",
      },
      booking: {
        offer_id: "off_ua875",
        booking_ref: "ATL84K",
        voidable: true,
        bookable: false,
      },
    };

    render(<InteractiveFlightCard card={flight} />);

    expect(effectiveSelection(screen.getByRole("heading", { name: "SFO to JFK" }))).toBe("text");
    expect(effectiveSelection(screen.getByText("$342"))).toBe("text");
    expect(effectiveSelection(screen.getByText("Ref ATL84K"))).toBe("text");
    expect(effectiveSelection(screen.getByText(/United UA 875/))).toBe("text");
    expect(effectiveSelection(screen.getByText("1 carry-on included"))).toBe("text");

    expect(effectiveSelection(screen.getByRole("button", { name: "Void / Cancel" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Change flight" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("link", { name: "Open" }))).toBe("none");
    const voidTexts = screen.getAllByText("24h free void");
    expect(effectiveSelection(voidTexts[0] ?? null)).toBe("none");
    expect(effectiveSelection(voidTexts[1] ?? null)).toBe("text");
  });

  it("puts select-text on InteractiveFinanceCard spend totals and transactions and select-none on filters and actions", () => {
    const finance: FinanceSpendCard = {
      kind: "finance_spend",
      title: "Monthly Spending",
      period: "Last 30 days",
      currency: "USD",
      total_minor: 520_000,
      sources: ["Mercury"],
      categories: [
        { id: "cloud", name: "Cloud", amount_minor: 320_000, transaction_count: 1 },
        { id: "saas", name: "SaaS", amount_minor: 200_000, transaction_count: 1 },
      ],
      transactions: [
        {
          merchant: "AWS",
          category_id: "cloud",
          amount_minor: 320_000,
          currency: "USD",
          date: "Dec 14",
          account: "Mercury Checking",
        },
      ],
    };

    render(<InteractiveFinanceCard card={finance} />);

    expect(effectiveSelection(screen.getByText("$5,200.00"))).toBe("text");
    expect(effectiveSelection(screen.getByText("AWS"))).toBe("text");
    expect(effectiveSelection(screen.getAllByText("$3,200.00")[0] ?? null)).toBe("text");

    expect(effectiveSelection(screen.getByRole("button", { name: "Cloud" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Ask about this spend" }))).toBe(
      "none",
    );
  });

  it("puts select-text on InteractivePortfolioCard values and tickers and select-none on filter chips and actions", () => {
    const portfolio: PortfolioCard = {
      kind: "portfolio",
      title: "Brokerage Snapshot",
      as_of: "Dec 17",
      currency: "USD",
      total_minor: 12_500_000,
      change_label: "+2.4% today",
      sources: ["Fidelity"],
      holdings: [
        {
          name: "Vanguard S&P 500 ETF",
          symbol: "VOO",
          source: "Fidelity",
          asset_class: "etf",
          value_minor: 8_000_000,
          allocation_pct: 64,
          change_pct: 1.8,
        },
        {
          name: "US Treasury Bill",
          symbol: "SGOV",
          source: "Fidelity",
          asset_class: "treasury",
          value_minor: 4_500_000,
          allocation_pct: 36,
          change_pct: 0.1,
        },
      ],
    };

    render(<InteractivePortfolioCard card={portfolio} />);

    expect(effectiveSelection(screen.getByText("$125,000.00"))).toBe("text");
    expect(effectiveSelection(screen.getByText("Vanguard S&P 500 ETF"))).toBe("text");
    expect(effectiveSelection(screen.getByText("VOO"))).toBe("text");
    expect(effectiveSelection(screen.getByText("$80,000.00"))).toBe("text");

    expect(effectiveSelection(screen.getByRole("button", { name: "All" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "ETFs" }))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Analyze portfolio" }))).toBe(
      "none",
    );
  });

  it("separates data values from chrome on hotel, dining, place, event, and plain info cards", () => {
    const hotel: HotelCard = {
      kind: "hotel",
      name: "1 Hotel Brooklyn Bridge",
      location: "60 Furman St, Brooklyn, NY",
      dates: "Dec 17-20",
      price: "$298/night",
      rating: 4.7,
      confirmation: null,
      url: "https://1hotels.example/",
      stay: { total_price: "$894 total", nights: 3, cancellation: "Free cancellation" },
    };
    const dining: ReservationCard = {
      kind: "reservation",
      venue: "Nopa",
      category: "Restaurant",
      when: "Fri Dec 18",
      party_size: "Party of 2",
      location: "560 Divisadero St",
      confirmation: null,
      url: "https://nopasf.example/",
      availability: { platform: "Resy", party_size: 2, slots: ["7:00 PM", "8:15 PM"] },
    };
    const place: PlaceCard = {
      kind: "place",
      name: "Sightglass Coffee",
      category: "Cafe",
      location: "SoMa",
      url: "https://sightglass.example/",
      rating: 4.6,
      price_level: "$$",
      note: null,
      detail: { address: "270 7th St, San Francisco, CA", open_now: true, hours: ["7 AM - 5 PM"] },
    };
    const event: EventCard = {
      kind: "event",
      title: "Dune: Part Two",
      venue: "AMC Metreon 16",
      date: "Fri Dec 18",
      url: "https://amc.example/",
      showtimes: [{ time: "7:30 PM", format: "IMAX" }],
    };

    render(
      <div>
        <InteractiveHotelCard card={hotel} />
        <InteractiveDiningCard card={dining} />
        <InteractivePlaceCard card={place} />
        <InteractiveEventCard card={event} />
        <InfoCards
          cards={[
            {
              at: null,
              card: {
                kind: "headline",
                title: "Q4 Revenue Report",
                source: "Bloomberg",
                published_at: null,
                why: "Earnings beat",
                url: "https://bloomberg.example/q4",
              },
            },
          ]}
        />
      </div>,
    );

    expect(
      effectiveSelection(screen.getByRole("heading", { name: "1 Hotel Brooklyn Bridge" })),
    ).toBe("text");
    expect(effectiveSelection(screen.getByText("$894 total"))).toBe("text");
    expect(effectiveSelection(screen.getByText("Hotel"))).toBe("none");

    expect(effectiveSelection(screen.getByRole("heading", { name: "Nopa" }))).toBe("text");
    expect(effectiveSelection(screen.getByRole("button", { name: "7:00 PM" }))).toBe("none");

    expect(effectiveSelection(screen.getByRole("heading", { name: "Sightglass Coffee" }))).toBe(
      "text",
    );
    expect(effectiveSelection(screen.getByText(/270 7th St/))).toBe("text");
    expect(effectiveSelection(screen.getByRole("button", { name: "Copy address" }))).toBe("none");

    expect(effectiveSelection(screen.getByRole("heading", { name: "Dune: Part Two" }))).toBe(
      "text",
    );
    expect(effectiveSelection(screen.getByRole("button", { name: "7:30 PM IMAX" }))).toBe("none");

    expect(effectiveSelection(screen.getByRole("heading", { name: "Q4 Revenue Report" }))).toBe(
      "text",
    );
    expect(effectiveSelection(screen.getByText("Headlines"))).toBe("none");
  });

  it("keeps ProductRichCard data values selectable when rendered standalone", () => {
    const product: ProductCard = {
      kind: "product",
      name: "Aeropress Original",
      seller: "AeroPress",
      price: "$39.95",
      url: "https://aeropress.example/",
      rating: 4.9,
      availability: "In stock",
      rich: { in_stock: true },
    };
    renderWithQuery(<ProductRichCard card={product} />);
    expect(effectiveSelection(screen.getByText("$39.95"))).toBe("text");
    expect(effectiveSelection(screen.getByRole("link", { name: "Open" }))).toBe("none");
  });
});

describe("CanvasFrameBars selective text selection", () => {
  it("puts select-none on bar chrome and select-text on link, routine, and action data details", () => {
    const noop = vi.fn();
    render(
      <div>
        <FeedbackBar feedback={null} saving={false} onRate={noop} />
        <UpdateBanner routineName="Daily Brief" onApply={noop} onDismiss={noop} />
        <RoutineStrip
          routine={{ id: "rt_1", name: "Pipeline digest", enabled: true }}
          running={false}
          busy={false}
          onRun={noop}
          onView={noop}
        />
        <LinkGuard url="https://linear.app/atlas/issue/ENG-49" onCancel={noop} onOpen={noop} />
        <RoutineGuard
          routine={{ routineId: "rt_weekly_sync", label: "Weekly customer sync" }}
          busy={false}
          onCancel={noop}
          onRun={noop}
        />
        <ActionGuard
          proposal={{
            label: "Send invoice",
            action: "stripe.send_invoice",
            summary: "Send invoice #INV-204 to Acme Corp",
            prompt: "Send invoice INV-204 for $4,200 to billing@acme.example",
          }}
          onCancel={noop}
          onPropose={noop}
        />
      </div>,
    );

    expect(effectiveSelection(screen.getByText("How was this page?"))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Good page" }))).toBe("none");

    expect(effectiveSelection(screen.getByText(/New updates available/))).toBe("none");
    expect(effectiveSelection(screen.getByRole("button", { name: "Apply latest" }))).toBe("none");

    expect(effectiveSelection(screen.getByText("Updated by Pipeline digest"))).toBe("text");
    expect(effectiveSelection(screen.getByRole("button", { name: "View routine" }))).toBe("none");

    expect(effectiveSelection(screen.getByText("This page wants to open a link"))).toBe("none");
    expect(effectiveSelection(screen.getByText("https://linear.app/atlas/issue/ENG-49"))).toBe(
      "text",
    );
    expect(effectiveSelection(screen.getByRole("button", { name: "Open link" }))).toBe("none");

    expect(effectiveSelection(screen.getByText("This page wants to run a routine"))).toBe("none");
    expect(effectiveSelection(screen.getByText("Weekly customer sync"))).toBe("text");
    expect(effectiveSelection(screen.getByText("rt_weekly_sync"))).toBe("text");

    expect(effectiveSelection(screen.getByText("This page wants to propose an action"))).toBe(
      "none",
    );
    expect(effectiveSelection(screen.getByText("Send invoice · stripe.send_invoice"))).toBe("text");
    expect(effectiveSelection(screen.getByText("Send invoice #INV-204 to Acme Corp"))).toBe("text");
    expect(
      effectiveSelection(
        screen.getByText("Send invoice INV-204 for $4,200 to billing@acme.example"),
      ),
    ).toBe("text");
    expect(effectiveSelection(screen.getByRole("button", { name: "Propose in Atlas" }))).toBe(
      "none",
    );
  });
});
