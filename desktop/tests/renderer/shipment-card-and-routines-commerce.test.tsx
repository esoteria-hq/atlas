// 4-stage ShipmentCardView with folded scan history and Routines Active deliveries & Watches.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type {
  CommerceListResult,
  DeliveryView,
  ProfileEventFrame,
  ShipmentCard,
  WatchView,
} from "../../src/contract/generated";
import { upsertCommerceDelivery } from "../../src/renderer/api/engine-commerce-tracking";
import { ShipmentCardView } from "../../src/renderer/app/cards/ShipmentCard";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const TRACKING_URL = "https://www.ups.com/track?tracknum=1Z999AA10123456784";

function shipmentCard(overrides: Partial<ShipmentCard> = {}): ShipmentCard {
  return {
    kind: "shipment",
    item: "Breville Bambino Plus",
    carrier: "UPS",
    status: "Out for delivery",
    url: TRACKING_URL,
    arrival: "today by 7 PM",
    tracking: {
      delivery_id: "del-1",
      stage: "out_for_delivery",
      order_number: "BB-4821",
      merchant: "Breville",
      latest_scan: "Loaded on UPS delivery vehicle in San Francisco, CA",
      previous_updates: [
        "Shipped · Departed Oakland hub (Yesterday 9:14 PM)",
        "Ordered · Confirmed by Breville (Dec 13 2:10 PM)",
      ],
      superseded_count: 2,
    },
    ...overrides,
  };
}

function deliveryRow(overrides: Partial<DeliveryView> = {}): DeliveryView {
  return {
    id: "del-1",
    merchant: "Fellow",
    order_number: "FL-9032",
    item_summary: "Fellow Ode Gen 2 Grinder",
    carrier: "FedEx",
    tracking_url: "https://www.fedex.com/fedextrack/?trknbr=778899001122",
    stage: "out_for_delivery",
    status_headline: "On FedEx vehicle for delivery",
    arrival_text: "today by 5 PM",
    latest_scan: "South San Francisco depot at 7:42 AM",
    previous_updates: [
      "Shipped · Left Memphis facility (Dec 14 11:05 PM)",
      "Ordered · Label created (Dec 13 4:30 PM)",
    ],
    superseded_count: 2,
    ...overrides,
  };
}

function watchRow(overrides: Partial<WatchView> = {}): WatchView {
  return {
    id: "watch-1",
    kind: "buy_then",
    title: "Breville Bambino Plus",
    merchant: "Breville",
    product_url: "https://www.breville.com/us/en/products/espresso/bes500.html",
    target_price_minor: 35_000,
    current_price_minor: 39_900,
    ceiling_price_minor: 38_000,
    currency: "USD",
    target_display: "$350.00",
    current_display: "$399.00",
    ceiling_display: "$380.00",
    savings_minor: 14_400,
    savings_display: "$144.00",
    seller_lock: "Breville Direct",
    status: "active",
    last_note: "Waiting for price below $380.00",
    ...overrides,
  };
}

describe("ShipmentCardView 4-stage progress and folded scan history", () => {
  it("renders Ordered stage with solid Ink first segment and neutral pill", () => {
    render(
      <ShipmentCardView
        card={shipmentCard({
          status: "Order confirmed",
          arrival: "Dec 19",
          tracking: {
            stage: "ordered",
            merchant: "Breville",
            order_number: "BB-4821",
            previous_updates: [],
            superseded_count: 0,
          },
        })}
      />,
    );

    const card = screen.getByRole("region", { name: "Breville Bambino Plus" });
    expect(card).toHaveTextContent("Breville");
    expect(card).toHaveTextContent("Order #BB-4821");
    const pill = card.querySelector('[data-shipment-stage="ordered"]');
    expect(pill).toHaveTextContent("Ordered");
    expect(pill).toHaveClass("bg-paper-2", "text-ink");

    const orderedStep = card.querySelector('[data-stage-step="ordered"]');
    const shippedStep = card.querySelector('[data-stage-step="shipped"]');
    expect(orderedStep?.querySelector("span")?.className).toContain("bg-ink");
    expect(shippedStep?.querySelector("span")?.className).toContain("bg-paper-3");
    expect(within(card).queryByRole("button", { name: /Updated/ })).toBeNull();
    const track = within(card).getByRole("link", { name: "Track package" });
    expect(track).toHaveAttribute("href", TRACKING_URL);
    expect(track).toHaveAttribute("target", "_blank");
    expect(track).toHaveAttribute("rel", "noreferrer");
  });

  it("renders Out for delivery in Plum with Ink completed segments and folded Updated history", async () => {
    const user = userEvent.setup();
    render(<ShipmentCardView card={shipmentCard()} />);

    const card = screen.getByRole("region", { name: "Breville Bambino Plus" });
    const pill = card.querySelector('[data-card-state="working"]');
    expect(pill).toHaveTextContent("Out for delivery");
    expect(pill).toHaveClass("bg-work-soft", "text-work");

    const orderedBar = card.querySelector('[data-stage-step="ordered"] span');
    const shippedBar = card.querySelector('[data-stage-step="shipped"] span');
    const outBar = card.querySelector('[data-stage-step="out_for_delivery"] span');
    const deliveredBar = card.querySelector('[data-stage-step="delivered"] span');
    expect(orderedBar?.className).toContain("bg-ink");
    expect(shippedBar?.className).toContain("bg-ink");
    expect(outBar?.className).toContain("bg-work");
    expect(deliveredBar?.className).toContain("bg-paper-3");

    expect(card).toHaveTextContent("UPS · Out for delivery · arrives today by 7 PM");
    expect(card).toHaveTextContent("Loaded on UPS delivery vehicle in San Francisco, CA");

    const toggle = within(card).getByRole("button", { name: /Updated · 2 earlier scans/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(within(card).queryByRole("list", { name: "Earlier scans" })).toBeNull();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const history = within(card).getByRole("list", { name: "Earlier scans" });
    expect(history).toHaveTextContent("Shipped · Departed Oakland hub (Yesterday 9:14 PM)");
    expect(history).toHaveTextContent("Ordered · Confirmed by Breville (Dec 13 2:10 PM)");

    await user.click(toggle);
    expect(within(card).queryByRole("list", { name: "Earlier scans" })).toBeNull();
  });

  it("renders Delivered stage as Ink on Chalk with zero green and supports singular scan copy", () => {
    const { container } = render(
      <ShipmentCardView
        card={shipmentCard({
          status: "Delivered at front door",
          arrival: "today at 2:15 PM",
          tracking: {
            stage: "delivered",
            merchant: "Hoka",
            order_number: "HK-1009",
            previous_updates: ["Out for delivery · Courier in neighborhood"],
            superseded_count: 1,
          },
        })}
      />,
    );

    const card = screen.getByRole("region", { name: "Breville Bambino Plus" });
    const pill = card.querySelector('[data-shipment-stage="delivered"]');
    expect(pill).toHaveTextContent("Delivered");
    expect(pill).toHaveClass("bg-paper-2", "text-ink");
    expect(container.innerHTML).not.toMatch(/green|emerald|#15803d|#4ade80/i);

    for (const key of ["ordered", "shipped", "out_for_delivery", "delivered"]) {
      const bar = card.querySelector(`[data-stage-step="${key}"] span`);
      expect(bar?.className).toContain("bg-ink");
    }
    expect(within(card).getByRole("button", { name: /Updated · 1 earlier scan$/ })).toBeVisible();
  });

  it("renders Delayed and Cancelled stages with Warn pill styling", () => {
    const { rerender } = render(
      <ShipmentCardView
        delivery={deliveryRow({
          stage: "delayed",
          status_headline: "Weather delay in transit",
          previous_updates: [],
          superseded_count: 0,
        })}
      />,
    );

    let card = screen.getByRole("region", { name: "Fellow Ode Gen 2 Grinder" });
    let pill = card.querySelector('[data-card-state="failure"]');
    expect(pill).toHaveTextContent("Delayed");
    expect(pill).toHaveClass("bg-warn-soft", "text-warn");

    rerender(
      <ShipmentCardView
        delivery={deliveryRow({
          stage: "cancelled",
          status_headline: "Shipment cancelled by merchant",
          previous_updates: [],
          superseded_count: 0,
        })}
      />,
    );

    card = screen.getByRole("region", { name: "Fellow Ode Gen 2 Grinder" });
    pill = card.querySelector('[data-card-state="failure"]');
    expect(pill).toHaveTextContent("Cancelled");
    expect(pill).toHaveClass("bg-warn-soft", "text-warn");
  });
});

describe("Routines Active deliveries & Watches section", () => {
  it("renders nothing on Routines when deliveries and watches are empty", async () => {
    const { user } = await openMainWindow();
    await railTo(user, "Routines");
    await screen.findByRole("textbox", { name: "Tell Atlas what to do, and when" });
    expect(screen.queryByRole("region", { name: "Active deliveries" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Price, restock & reorder watches" })).toBeNull();
  });

  it("renders deliveries, watches, savings pill, paused ceiling badge, toggle, delete, and live updates", async () => {
    const engine = new FakeEngine();
    let state: CommerceListResult = {
      deliveries: [deliveryRow()],
      watches: [
        watchRow(),
        watchRow({
          id: "watch-2",
          kind: "restock",
          title: "Hoka Clifton 9 Wide",
          merchant: "Hoka",
          target_display: "",
          current_display: "$145.00",
          ceiling_display: "$135.00",
          savings_minor: 0,
          savings_display: "",
          seller_lock: "",
          status: "paused_over_ceiling",
          last_note: "Paused: $145.00 exceeds $135.00 limit",
        }),
      ],
      monthly_savings_minor: 14_400,
      monthly_savings_display: "$144.00",
    };

    engine.handlers["commerce.list"] = (_params, { answer }) => answer(structuredClone(state));
    engine.handlers["commerce.watch_toggle"] = ({ watch_id, active }, { answer }) => {
      const nextStatus = active ? "active" : "paused";
      state = {
        ...state,
        watches: state.watches.map((w) => (w.id === watch_id ? { ...w, status: nextStatus } : w)),
      };
      const updated = state.watches.find((w) => w.id === watch_id);
      if (!updated) throw new Error(`Missing watch ${watch_id}`);
      answer({ watch: structuredClone(updated) });
    };
    engine.handlers["commerce.watch_delete"] = ({ watch_id }, { answer }) => {
      state = {
        ...state,
        watches: state.watches.filter((w) => w.id !== watch_id),
      };
      answer({ deleted: watch_id });
    };

    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");

    const deliveriesRegion = await screen.findByRole("region", { name: "Active deliveries" });
    expect(deliveriesRegion).toHaveTextContent("Saved $144.00 this month");
    expect(deliveriesRegion.querySelector(".bg-save")).toBeInTheDocument();
    expect(
      within(deliveriesRegion).getByRole("region", { name: "Fellow Ode Gen 2 Grinder" }),
    ).toBeVisible();

    const watchesRegion = screen.getByRole("region", { name: "Price, restock & reorder watches" });
    expect(watchesRegion).toHaveTextContent("Breville Bambino Plus");
    expect(watchesRegion).toHaveTextContent("Seller Breville Direct");
    expect(watchesRegion).toHaveTextContent("Save $144.00");
    expect(watchesRegion.querySelector(".bg-save-soft .bg-save")).toBeInTheDocument();

    const hokaRow = watchesRegion.querySelector('[data-commerce-watch="watch-2"]');
    if (!(hokaRow instanceof HTMLElement)) throw new Error("Missing watch-2 row");
    const overCeiling = within(hokaRow).getByText("Paused · over ceiling");
    expect(overCeiling).toHaveClass("bg-paper-3", "text-ink-2");

    const brevilleSwitch = within(watchesRegion).getByRole("switch", {
      name: "Breville Bambino Plus",
    });
    expect(brevilleSwitch).toHaveAttribute("aria-checked", "true");
    await user.click(brevilleSwitch);
    await waitFor(() => expect(brevilleSwitch).toHaveAttribute("aria-checked", "false"));
    expect(engine.paramsSent("commerce.watch_toggle")).toEqual([
      expect.objectContaining({ watch_id: "watch-1", active: false }),
    ]);

    await user.click(
      within(watchesRegion).getByRole("button", { name: "Remove Hoka Clifton 9 Wide" }),
    );
    await waitFor(() =>
      expect(within(watchesRegion).queryByText("Hoka Clifton 9 Wide")).toBeNull(),
    );
    expect(engine.paramsSent("commerce.watch_delete")).toEqual([
      expect.objectContaining({ watch_id: "watch-2" }),
    ]);

    const nextState: CommerceListResult = {
      ...state,
      deliveries: [
        deliveryRow({
          stage: "delivered",
          status_headline: "Delivered at front porch",
          previous_updates: [
            "Out for delivery · On FedEx vehicle",
            "Shipped · Left Memphis facility",
            "Ordered · Label created",
          ],
          superseded_count: 3,
        }),
      ],
    };
    const frame: ProfileEventFrame = {
      jsonrpc: "2.0",
      method: "event",
      params: { type: "commerce.changed", payload: { state: nextState } },
    };
    engine.socket.deliver(frame);
    expect(await within(deliveriesRegion).findByText(/Delivered at front porch/)).toBeVisible();
    expect(
      within(deliveriesRegion).getByRole("button", { name: /Updated · 3 earlier scans/ }),
    ).toBeVisible();
  });

  it("calls commerce.delivery_upsert cleanly via engine-commerce-tracking", async () => {
    const engine = new FakeEngine();
    const socketClass = engine.WebSocket;
    const { EngineClient } = await import("../../src/shared/engine-client");
    const client = new EngineClient({
      address: async () => ({ url: "ws://127.0.0.1:1/ws", token: "tok" }),
      openSocket: (url, protocols) => new socketClass(url, protocols),
    });
    engine.handlers["commerce.delivery_upsert"] = (params, { answer }) =>
      answer({
        delivery: deliveryRow({
          merchant: params.merchant,
          order_number: params.order_number,
          item_summary: params.item_summary,
          stage: params.stage,
          status_headline: params.status_headline,
        }),
        folded_previous: true,
      });
    client.start();
    const res = await upsertCommerceDelivery(client, {
      merchant: "Northwind",
      order_number: "NW-77",
      item_summary: "Studio kettle",
      carrier: "UPS",
      tracking_url: TRACKING_URL,
      stage: "shipped",
      status_headline: "Departed warehouse",
    });
    expect(res).toMatchObject({
      folded_previous: true,
      delivery: { merchant: "Northwind", stage: "shipped" },
    });
    client.close();
  });
});
