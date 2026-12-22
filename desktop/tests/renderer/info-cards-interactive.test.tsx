// Interactive travel, dining, maps, and events info cards rendered under Atlas's replies.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  EventCard,
  EventShowtime,
  FlightCard,
  HotelCard,
  InfoCard,
  PlaceCard,
  ReservationCard,
} from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const DATA_PREVIEW =
  "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='40' height='28'/>";

const PLACES: PlaceCard[] = [
  {
    kind: "place",
    name: "Nopa",
    category: "Restaurant",
    location: "Alamo Square, San Francisco",
    url: "https://nopasf.com/",
    rating: 4.6,
    price_level: "$$$",
    note: "Wood-fired Californian",
    detail: {
      coordinates: { lat: 37.7749, lng: -122.4375 },
      address: "560 Divisadero St, San Francisco, CA",
      phone: "+1 (415) 864-8643",
      open_now: true,
      hours: ["Mon-Sun: 5:00 PM - 11:00 PM", "Kitchen closes at 10:30 PM"],
    },
  },
  {
    kind: "place",
    name: "Foreign Cinema",
    category: "Restaurant",
    location: "Mission District, San Francisco",
    url: "https://foreigncinema.com/",
    rating: 4.5,
    price_level: "$$$",
    note: "Courtyard dinner",
    detail: {
      coordinates: { lat: 37.7564, lng: -122.4192 },
      address: "2534 Mission St, San Francisco, CA",
      phone: "+1 (415) 648-7600",
      open_now: false,
      hours: ["Tue-Sun: 5:30 PM - 10:00 PM"],
    },
  },
];

const FLIGHT_OFFER: FlightCard = {
  kind: "flight",
  route: "SFO to JFK",
  airline: "United UA 875",
  departure: "Thu Dec 17, 8:15 AM",
  arrival: "4:48 PM",
  stops: "Nonstop",
  price: "$342",
  confirmation: null,
  url: "https://www.united.com/",
  fare: {
    summary: "Main Cabin",
    carry_on: "1 carry-on included",
    change_fee: "Free changes",
    refund_policy: "Credit after 24h",
    void_window: "24h free void",
  },
  booking: {
    offer_id: "off_ua875_01",
    booking_ref: null,
    voidable: true,
    bookable: true,
  },
};

const FLIGHT_TICKETED: FlightCard = {
  kind: "flight",
  route: "JFK to SFO",
  airline: "Delta DL 412",
  departure: "Sun Dec 20, 6:00 PM",
  arrival: "9:35 PM",
  stops: "Nonstop",
  price: "$368",
  confirmation: "Conf #ATL84K",
  url: "https://www.delta.com/",
  fare: {
    summary: "Main Cabin",
    carry_on: "1 carry-on included",
    change_fee: "No change fee",
    refund_policy: "Refundable within 24h",
    void_window: "24h free void",
  },
  booking: {
    offer_id: "off_dl412_02",
    booking_ref: "ATL84K",
    voidable: true,
    bookable: false,
  },
};

const HOTELS: HotelCard[] = [
  {
    kind: "hotel",
    name: "1 Hotel Brooklyn Bridge",
    location: "Brooklyn, NY",
    dates: "Dec 17-20 (3 nights)",
    price: "$298/night",
    rating: 4.7,
    confirmation: null,
    url: "https://www.1hotels.com/brooklyn-bridge",
    stay: {
      total_price: "$894 total",
      nights: 3,
      cancellation: "Free cancellation until Dec 14",
      rebook_savings: "$114",
      photos: [DATA_PREVIEW, "Waterfront King Suite", "Rooftop terrace view"],
    },
  },
  {
    kind: "hotel",
    name: "The Hoxton Williamsburg",
    location: "Williamsburg, NY",
    dates: "Dec 17-20 (3 nights)",
    price: "$260/night",
    rating: 4.6,
    confirmation: null,
    url: "https://thehoxton.com/williamsburg/",
    stay: {
      total_price: "$780 total",
      nights: 3,
      cancellation: "Free cancellation until Dec 15",
      rebook_savings: null,
      photos: ["Cosy Room view"],
    },
  },
];

const DINING: ReservationCard = {
  kind: "reservation",
  venue: "Nopa",
  when: "Fri Dec 18",
  category: "Dining",
  party_size: "Party of 2",
  location: "Alamo Square, San Francisco",
  confirmation: null,
  url: "https://resy.com/cities/sf/nopa",
  availability: {
    party_size: 2,
    platform: "Resy",
    slots: ["6:15 PM", "7:00 PM", "7:45 PM"],
  },
};

const SHOWTIMES: EventShowtime[] = Array.from({ length: 14 }, (_, index) => {
  const hour = 10 + index;
  const displayHour = hour > 12 ? hour - 12 : hour;
  const suffix = hour >= 12 ? "PM" : "AM";
  return {
    time: `${displayHour}:15 ${suffix}`,
    format: index % 3 === 0 ? "IMAX" : index % 2 === 0 ? "Dolby" : null,
    booking_url: `https://www.amctheatres.com/showtime/${index + 1}`,
  };
});

const EVENT: EventCard = {
  kind: "event",
  title: "Dune: Messiah",
  venue: "AMC Metreon 16",
  url: "https://www.amctheatres.com/dune-messiah",
  date: "Fri Dec 18",
  rating: "PG-13",
  runtime: "2h 44m",
  director: "Denis Villeneuve",
  synopsis: "Paul Atreides confronts the consequences of his rule across the imperium.",
  cast: ["Timothee Chalamet", "Zendaya", "Florence Pugh"],
  showtimes: SHOWTIMES,
};

async function openWithCards(cards: InfoCard[], prompt = "Show options") {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), `${prompt}{Enter}`);
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.showInfoCards("show", cards, { quiet: true });
    run.complete("Here are the options.");
  });
  return { engine, ...opened };
}

const cardRegion = (name: string) => screen.getByRole("region", { name });

describe("interactive info cards", () => {
  it("renders a multi-place map, syncs pin selection, toggles hours, copies address, and searches area", async () => {
    const { engine, user } = await openWithCards(PLACES, "Dinner spots in SF");

    const map = screen.getByRole("group", { name: "Places map" });
    const pin1 = within(map).getByRole("button", { name: "Pin 1: Nopa" });
    const pin2 = within(map).getByRole("button", { name: "Pin 2: Foreign Cinema" });
    expect(pin1).toHaveAttribute("aria-pressed", "true");
    expect(pin2).toHaveAttribute("aria-pressed", "false");

    await user.click(pin2);
    expect(pin2).toHaveAttribute("aria-pressed", "true");
    expect(pin1).toHaveAttribute("aria-pressed", "false");
    expect(cardRegion("Foreign Cinema").querySelector("[data-selected='true']")).toBeTruthy();

    const nopa = cardRegion("Nopa");
    expect(nopa).toHaveTextContent("Open now");
    expect(nopa).toHaveTextContent("Rated 4.6");
    expect(within(nopa).queryByText("Mon-Sun: 5:00 PM - 11:00 PM")).not.toBeInTheDocument();

    await user.click(within(nopa).getByRole("button", { name: "Hours" }));
    expect(within(nopa).getByText("Mon-Sun: 5:00 PM - 11:00 PM")).toBeInTheDocument();

    await user.click(within(nopa).getByRole("button", { name: "Copy address" }));
    expect(await navigator.clipboard.readText()).toBe("560 Divisadero St, San Francisco, CA");

    await user.click(within(map).getByRole("button", { name: "Zoom in" }));
    await user.click(within(map).getByRole("button", { name: "Search this area" }));
    const followUp = await engine.nextRun();
    expect(followUp.prompt).toMatch(
      /^Search places near 37\.\d+, -122\.\d+ \(\d+(\.\d+)? km area\)$/,
    );
    await engineDoes(() => followUp.complete("Updated results."));

    await user.click(within(nopa).getByRole("button", { name: "Check tables" }));
    const tablesRun = await engine.nextRun();
    expect(tablesRun.prompt).toContain("Check live table availability at Nopa");
    await engineDoes(() => tablesRun.complete("Checking tables."));
  });

  it("renders rich flight fare rules, bookable offer actions, and ticketed void or change actions", async () => {
    const { engine, user } = await openWithCards(
      [FLIGHT_OFFER, FLIGHT_TICKETED],
      "Compare flights",
    );

    const offerCard = cardRegion("SFO to JFK");
    expect(offerCard).toHaveTextContent("Main Cabin");
    expect(offerCard).toHaveTextContent("1 carry-on included");
    expect(offerCard).toHaveTextContent("Free changes");
    expect(offerCard).toHaveTextContent("24h free void");

    await user.click(within(offerCard).getByRole("button", { name: "Hide fare rules" }));
    expect(within(offerCard).queryByText("1 carry-on included")).not.toBeInTheDocument();

    await user.click(within(offerCard).getByRole("button", { name: "Book in chat" }));
    const bookRun = await engine.nextRun();
    expect(bookRun.prompt).toContain("United UA 875");
    expect(bookRun.prompt).toContain("SFO to JFK");
    expect(bookRun.prompt).toContain("$342");
    expect(bookRun.prompt).toContain("off_ua875_01");
    await engineDoes(() => bookRun.complete("Starting booking."));

    const ticketedCard = cardRegion("JFK to SFO");
    expect(ticketedCard).toHaveTextContent("Ref ATL84K");
    await user.click(within(ticketedCard).getByRole("button", { name: "Void / Cancel" }));
    const voidRun = await engine.nextRun();
    expect(voidRun.prompt).toContain("ATL84K");
    expect(voidRun.prompt).toContain("Delta DL 412");
    await engineDoes(() => voidRun.complete("Checking void window."));

    await user.click(within(ticketedCard).getByRole("button", { name: "Change flight" }));
    const changeRun = await engine.nextRun();
    expect(changeRun.prompt).toContain("Change flight booking ATL84K");
    await engineDoes(() => changeRun.complete("Finding alternate flights."));
  });

  it("renders rich hotels with stay totals, inline photo lightbox, side-by-side compare, and atomic rebook", async () => {
    const { engine, user } = await openWithCards(HOTELS, "Hotels in Brooklyn");

    const oneHotel = cardRegion("1 Hotel Brooklyn Bridge");
    expect(oneHotel).toHaveTextContent("$894 total");
    expect(oneHotel).toHaveTextContent("3 nights");
    expect(oneHotel).toHaveTextContent("Free cancellation until Dec 14");

    const firstThumb = within(oneHotel).getByRole("button", {
      name: /View photo 1:/,
    });
    await user.click(firstThumb);

    const dialog = within(oneHotel).getByRole("dialog", {
      name: "1 Hotel Brooklyn Bridge photos",
    });
    expect(dialog).toHaveTextContent("Photo 1 of 3");
    const previewImg = within(dialog).getByRole("img");
    expect(previewImg.getAttribute("src")).toMatch(/^data:image\//);

    await user.click(within(dialog).getByRole("button", { name: "Next" }));
    expect(dialog).toHaveTextContent("Photo 2 of 3");
    expect(dialog).toHaveTextContent("Waterfront King Suite");

    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(
      within(oneHotel).queryByRole("dialog", { name: "1 Hotel Brooklyn Bridge photos" }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Compare · 2" }));
    const compare = screen.getByRole("region", { name: "Hotel comparison" });
    expect(compare).toHaveTextContent("1 Hotel Brooklyn Bridge");
    expect(compare).toHaveTextContent("The Hoxton Williamsburg");
    expect(compare).toHaveTextContent("$894 total");
    expect(compare).toHaveTextContent("$780 total");
    expect(compare).toHaveTextContent("Rated 4.7");
    expect(compare).toHaveTextContent("Rated 4.6");

    await user.click(within(oneHotel).getByRole("button", { name: "Atomic rebook (save $114)" }));
    const rebookRun = await engine.nextRun();
    expect(rebookRun.prompt).toContain("Atomic swap-on-confirm rebook");
    expect(rebookRun.prompt).toContain("1 Hotel Brooklyn Bridge");
    expect(rebookRun.prompt).toContain("$114");
    await engineDoes(() => rebookRun.complete("Locking replacement stay."));
  });

  it("selects a live dining time slot and dispatches a confirmation-gated booking turn", async () => {
    const { engine, user } = await openWithCards([DINING], "Find a table at Nopa");

    const diningCard = cardRegion("Nopa");
    expect(diningCard).toHaveTextContent("Resy");
    expect(diningCard).toHaveTextContent("Party of 2");
    expect(
      within(diningCard).queryByRole("button", { name: /Reserve 7:00 PM/ }),
    ).not.toBeInTheDocument();

    await user.click(within(diningCard).getByRole("button", { name: "7:00 PM" }));
    const reserveBtn = within(diningCard).getByRole("button", {
      name: "Reserve 7:00 PM for 2",
    });
    await user.click(reserveBtn);

    const run = await engine.nextRun();
    expect(run.prompt).toContain("Reserve Nopa at 7:00 PM for 2 guests");
    expect(run.prompt).toContain("Resy");
    await engineDoes(() => run.complete("Holding table."));
  });

  it("displays event metadata, expandable synopsis, and expands 14 showtimes from 8", async () => {
    const { engine, user } = await openWithCards([EVENT], "Movie showtimes tonight");

    const eventCard = cardRegion("Dune: Messiah");
    expect(eventCard).toHaveTextContent("AMC Metreon 16");
    expect(eventCard).toHaveTextContent("Rated PG-13");
    expect(eventCard).toHaveTextContent("2h 44m");
    expect(eventCard).toHaveTextContent("Dir. Denis Villeneuve");
    expect(eventCard).toHaveTextContent("Timothee Chalamet, Zendaya, Florence Pugh");

    await user.click(within(eventCard).getByRole("button", { name: "Synopsis" }));
    expect(eventCard).toHaveTextContent(
      "Paul Atreides confronts the consequences of his rule across the imperium.",
    );

    const showtimeGroup = within(eventCard).getByRole("group", { name: "Showtimes" });
    expect(within(showtimeGroup).getAllByRole("button")).toHaveLength(8);

    await user.click(within(eventCard).getByRole("button", { name: "Show all 14 showtimes" }));
    expect(within(showtimeGroup).getAllByRole("button")).toHaveLength(14);
    expect(within(eventCard).getByRole("button", { name: "Show fewer" })).toBeInTheDocument();

    await user.click(within(showtimeGroup).getByRole("button", { name: "10:15 AM IMAX" }));
    expect(within(eventCard).getByRole("link", { name: "Tickets" })).toHaveAttribute(
      "href",
      "https://www.amctheatres.com/showtime/1",
    );

    await user.click(within(eventCard).getByRole("button", { name: "Select 10:15 AM IMAX" }));
    const ticketRun = await engine.nextRun();
    expect(ticketRun.prompt).toContain("Dune: Messiah");
    expect(ticketRun.prompt).toContain("AMC Metreon 16");
    expect(ticketRun.prompt).toContain("10:15 AM IMAX");
    await engineDoes(() => ticketRun.complete("Checking seats."));
  });
});
