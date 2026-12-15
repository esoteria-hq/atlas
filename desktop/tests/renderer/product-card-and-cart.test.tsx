// Rich product cards, carousels, live 14-day store-grouped cart state, and CartDrawer tests.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CartAddParams,
  CartCheckoutParams,
  CartClearParams,
  CartListResult,
  CartRemoveParams,
  CartUpdateParams,
  ProductCard,
  WatchCreateParams,
} from "../../src/contract/generated";
import {
  type CommerceApi,
  commerceApi,
  commerceSources,
  useCommerceApi,
} from "../../src/renderer/api/engine-commerce";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ProductCarousel, ProductRichCard } from "../../src/renderer/app/cards/ProductCard";
import { CartDrawer } from "../../src/renderer/app/session/CartDrawer";
import { CartHeaderButton } from "../../src/renderer/app/session/CartHeaderButton";
import { type SessionCartState, useSessionCart } from "../../src/renderer/store/cart";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { tellEach } from "./fake-socket";

const TINY_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";

const RICH_ESPRESSO: ProductCard = {
  kind: "product",
  name: "Breville Bambino Plus",
  seller: "Breville",
  price: "$399.95",
  url: "https://breville.example/bambino-plus",
  rating: 4.8,
  availability: "In stock",
  rich: {
    image_data_url: TINY_PNG,
    original_price: "$499.95",
    savings_label: "Save $100",
    rating_count: 1420,
    review_summary: "Fast heat-up and consistent steam wand",
    badge: "Top pick",
    store_domain: "breville.example",
    in_stock: true,
    about: "Three-second ThermoJet heating with automatic milk microfoam.",
    variants: [
      {
        label: "Brushed Steel",
        color_hex: "#d6d4cf",
        price: "$399.95",
        url: "https://breville.example/bambino-plus/steel",
        image_data_url: TINY_PNG,
        in_stock: true,
      },
      {
        label: "Matte Black",
        color_hex: "#1c1b18",
        price: "$429.95",
        url: "https://breville.example/bambino-plus/black",
        image_data_url: "https://cdn.breville.example/unsafe-remote.jpg",
        in_stock: false,
      },
    ],
    offers: [
      {
        seller: "Breville Direct",
        price: "$399.95",
        url: "https://breville.example/bambino-plus",
        delivery: "Free 2-day delivery",
        in_stock: true,
        note: "2-year warranty",
      },
      {
        seller: "Northwind Kitchen",
        price: "$419.00",
        url: "https://northwind.example/bambino",
        delivery: "Arrives Fri",
        in_stock: true,
        note: "",
      },
    ],
    specs: [
      { label: "Pressure", value: "9 bar" },
      { label: "Water tank", value: "1.9 L" },
    ],
  },
};

const SECOND_GRINDER: ProductCard = {
  kind: "product",
  name: "Fellow Ode Brew Grinder",
  seller: "Fellow",
  price: "$295.00",
  url: "https://fellow.example/ode",
  rating: 4.7,
  availability: "In stock",
  rich: {
    image_data_url: "https://fellow.example/remote-blocked.png",
    store_domain: "fellow.example",
    in_stock: true,
  },
};

function startTestEngine() {
  const fake = new FakeEngine();
  vi.stubGlobal("WebSocket", fake.WebSocket);
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { fake, client, queries };
}

function makeCart(groups: CartListResult["groups"], sessionId = "session-cart-1"): CartListResult {
  const totalCount = groups.reduce(
    (sum, group) =>
      sum + (group.items ?? []).reduce((itemSum, item) => itemSum + (item.quantity ?? 0), 0),
    0,
  );
  return { session_id: sessionId, total_count: totalCount, groups };
}

function CartTestShell({
  sessionId,
  initialOpen = false,
  onCheckoutPrompt,
  onApiReady,
}: {
  sessionId: string;
  initialOpen?: boolean;
  onCheckoutPrompt?: (prompt: string) => void;
  onApiReady?: (api: CommerceApi) => void;
}) {
  const api = useCommerceApi();
  onApiReady?.(api);
  const [open, setOpen] = useState(initialOpen);
  const cart: SessionCartState = useSessionCart(sessionId);
  return (
    <div>
      <CartHeaderButton totalCount={cart.totalCount} open={open} onClick={() => setOpen(true)} />
      <CartDrawer
        sessionId={sessionId}
        open={open}
        onClose={() => setOpen(false)}
        onCheckoutPrompt={onCheckoutPrompt}
      />
    </div>
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProductRichCard and ProductCarousel", () => {
  it("renders safe data images, blocks remote urls with monogram fallback, and shows amber Save badge", async () => {
    const user = userEvent.setup();
    const { client, queries } = startTestEngine();
    try {
      const { container } = render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <ProductRichCard card={RICH_ESPRESSO} sessionId="session-cart-1" />
          </EngineContext>
        </QueryClientProvider>,
      );

      const img = screen.getByRole("img", { name: "Breville Bambino Plus" });
      expect(img.getAttribute("src")).toBe(TINY_PNG);
      expect(screen.getByText("Save $100")).toBeTruthy();
      expect(screen.getByText("$499.95").tagName).toBe("S");
      expect(
        screen.getByText("Rated 4.8 (1,420) · Fast heat-up and consistent steam wand"),
      ).toBeTruthy();
      expect(container.querySelector(".bg-save")).not.toBeNull();
      expect(container.innerHTML).not.toMatch(/text-green|bg-green|emerald|text-work/);

      await user.click(screen.getByRole("button", { name: /Matte Black/i }));
      expect(screen.queryByRole("img")).toBeNull();
      expect(screen.getByText("BR")).toBeTruthy();
      expect(screen.getByText("$429.95")).toBeTruthy();
      expect(screen.getByText("Out of stock")).toBeTruthy();
      const addButton = screen.getByRole("button", { name: "Add to cart" }) as HTMLButtonElement;
      expect(addButton.disabled).toBe(true);
      expect(screen.getByRole("link", { name: "Open" }).getAttribute("href")).toBe(
        "https://breville.example/bambino-plus/black",
      );
    } finally {
      client.close();
    }
  });

  it("toggles Where to buy & Specs panels and calls cart.add, commerce.watch_create, and External Open", async () => {
    const user = userEvent.setup();
    const { fake, client, queries } = startTestEngine();
    const added: CartAddParams[] = [];
    const watches: WatchCreateParams[] = [];
    fake.handlers["cart.add"] = (params, { answer }) => {
      const payload = params as CartAddParams;
      added.push(payload);
      answer(makeCart([], payload.session_id));
    };
    fake.handlers["commerce.watch_create"] = (params, { answer }) => {
      const payload = params as WatchCreateParams;
      watches.push(payload);
      answer({
        id: "watch-1",
        kind: payload.kind,
        title: payload.title,
        merchant: payload.merchant,
        product_url: payload.product_url,
        current_price_minor: payload.current_price_minor ?? 0,
        target_price_minor: payload.target_price_minor ?? 0,
        currency: payload.currency ?? "USD",
        status: "active",
      });
    };

    try {
      render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <ProductRichCard card={RICH_ESPRESSO} sessionId="session-cart-1" />
          </EngineContext>
        </QueryClientProvider>,
      );

      await user.click(screen.getByRole("button", { name: /Where to buy \(2\)/i }));
      expect(screen.getByText("Breville Direct")).toBeTruthy();
      expect(screen.getByText("Northwind Kitchen")).toBeTruthy();

      await user.click(screen.getByRole("button", { name: /Specs & about/i }));
      expect(
        screen.getByText("Three-second ThermoJet heating with automatic milk microfoam."),
      ).toBeTruthy();
      expect(screen.getByText("9 bar")).toBeTruthy();

      await user.click(screen.getByRole("button", { name: "Add to cart" }));
      await waitFor(() => expect(added).toHaveLength(1));
      expect(added[0]).toMatchObject({
        session_id: "session-cart-1",
        store_name: "Breville",
        store_domain: "breville.example",
        product_name: "Breville Bambino Plus",
        variant_label: "Brushed Steel",
        unit_price_minor: 39995,
        currency: "USD",
        quantity: 1,
        original_price_minor: 49995,
      });

      const openLink = screen.getByRole("link", { name: "Open" });
      expect(openLink.getAttribute("target")).toBe("_blank");
      expect(openLink.getAttribute("rel")).toBe("noreferrer");

      await user.click(screen.getByRole("button", { name: /Matte Black/i }));
      await user.click(screen.getByRole("button", { name: "Notify me" }));
      const settled = await screen.findByRole("status");
      expect(settled.textContent).toContain("Watching in Routines");
      expect(settled.className).toContain("bg-paper-2");
      expect(settled.className).toContain("text-ink");
      expect(settled.className).not.toMatch(/green|emerald/);
      expect(watches[0]).toMatchObject({
        kind: "restock",
        merchant: "Breville",
        product_url: "https://breville.example/bambino-plus/black",
      });
    } finally {
      client.close();
    }
  });

  it("steps through multiple products in ProductCarousel and updates item counter", async () => {
    const user = userEvent.setup();
    const { client, queries } = startTestEngine();
    try {
      render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <ProductCarousel cards={[RICH_ESPRESSO, SECOND_GRINDER]} sessionId="session-cart-1" />
          </EngineContext>
        </QueryClientProvider>,
      );

      expect(screen.getByText("1 of 2 products")).toBeTruthy();
      const prevBtn = screen.getByRole("button", { name: "Previous product" }) as HTMLButtonElement;
      const nextBtn = screen.getByRole("button", { name: "Next product" }) as HTMLButtonElement;
      expect(prevBtn.disabled).toBe(true);
      expect(nextBtn.disabled).toBe(false);

      await user.click(nextBtn);
      expect(screen.getByText("2 of 2 products")).toBeTruthy();
      expect(prevBtn.disabled).toBe(false);
      expect(nextBtn.disabled).toBe(true);

      await user.click(prevBtn);
      expect(screen.getByText("1 of 2 products")).toBeTruthy();
    } finally {
      client.close();
    }
  });
});

describe("useSessionCart, CartHeaderButton, and CartDrawer", () => {
  it("syncs live cart.changed events, adjusts quantities, removes items, and starts/cancels checkout", async () => {
    const user = userEvent.setup();
    const { fake, client, queries } = startTestEngine();
    expect(commerceApi.of(client)).toBeTruthy();
    expect(typeof commerceSources(client).listCart).toBe("function");

    const updatedCalls: CartUpdateParams[] = [];
    const removedCalls: CartRemoveParams[] = [];
    const clearedCalls: CartClearParams[] = [];
    const checkoutCalls: CartCheckoutParams[] = [];
    const prompts: string[] = [];

    let serverCart = makeCart([
      {
        store_name: "Breville",
        store_domain: "breville.example",
        item_count: 1,
        subtotal_minor: 39995,
        subtotal_display: "$399.95",
        checking_out: false,
        items: [
          {
            id: "item-1",
            session_id: "session-cart-1",
            store_name: "Breville",
            store_domain: "breville.example",
            product_name: "Breville Bambino Plus",
            variant_label: "Brushed Steel",
            product_url: "https://breville.example/bambino-plus/steel",
            unit_price_minor: 39995,
            currency: "USD",
            quantity: 1,
            price_display: "$399.95",
            line_total_display: "$399.95",
            savings_display: "Save $100",
            image_data_url: TINY_PNG,
            days_remaining: 14,
            status: "active",
          },
        ],
      },
      {
        store_name: "Fellow",
        store_domain: "fellow.example",
        item_count: 2,
        subtotal_minor: 7000,
        subtotal_display: "$70.00",
        checking_out: false,
        items: [
          {
            id: "item-2",
            session_id: "session-cart-1",
            store_name: "Fellow",
            store_domain: "fellow.example",
            product_name: "Fellow Carter Move Mug",
            variant_label: "12 oz Cargo Green",
            product_url: "https://fellow.example/mug",
            unit_price_minor: 3500,
            currency: "USD",
            quantity: 2,
            price_display: "$35.00",
            line_total_display: "$70.00",
            savings_display: "",
            image_data_url: "https://fellow.example/remote-ignored.png",
            days_remaining: 3,
            status: "active",
          },
        ],
      },
    ]);

    fake.handlers["cart.list"] = (_params, { answer }) => answer(serverCart);
    fake.handlers["cart.update"] = (params, { answer }) => {
      const payload = params as CartUpdateParams;
      updatedCalls.push(payload);
      serverCart = makeCart(
        serverCart.groups.map((g) => ({
          ...g,
          items: (g.items ?? []).map((it) =>
            it.id === payload.item_id
              ? {
                  ...it,
                  quantity: payload.quantity,
                  line_total_display: `$${(((it.unit_price_minor ?? 0) * payload.quantity) / 100).toFixed(2)}`,
                }
              : it,
          ),
        })),
      );
      answer(serverCart);
    };
    fake.handlers["cart.remove"] = (params, { answer }) => {
      const payload = params as CartRemoveParams;
      removedCalls.push(payload);
      serverCart = makeCart(
        serverCart.groups
          .map((g) => ({
            ...g,
            items: (g.items ?? []).filter((it) => it.id !== payload.item_id),
          }))
          .filter((g) => (g.items ?? []).length > 0),
      );
      answer(serverCart);
    };
    fake.handlers["cart.checkout"] = (params, { answer }) => {
      const payload = params as CartCheckoutParams;
      checkoutCalls.push(payload);
      serverCart = makeCart(
        serverCart.groups.map((g) =>
          g.store_domain === payload.store_domain ? { ...g, checking_out: !payload.cancel } : g,
        ),
      );
      answer({
        cart: serverCart,
        prompt: payload.cancel ? "" : `Checkout items at ${payload.store_domain}`,
      });
    };
    fake.handlers["cart.clear"] = (params, { answer }) => {
      clearedCalls.push(params as CartClearParams);
      serverCart = makeCart([]);
      answer(serverCart);
    };

    try {
      render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <CartTestShell
              sessionId="session-cart-1"
              onCheckoutPrompt={(prompt) => prompts.push(prompt)}
            />
          </EngineContext>
        </QueryClientProvider>,
      );

      const headerBtn = await screen.findByRole("button", { name: "Open cart with 3 items" });
      expect(headerBtn.textContent).toContain("Cart (3)");
      await user.click(headerBtn);

      const dialog = await screen.findByRole("dialog");
      const brevilleSection = within(dialog).getByRole("region", { name: "Breville" });
      expect(within(brevilleSection).getByText("14 days left")).toBeTruthy();
      expect(within(brevilleSection).getByText("Save $100")).toBeTruthy();

      const fellowSection = within(dialog).getByRole("region", { name: "Fellow" });
      expect(within(fellowSection).getByText("3 days left")).toBeTruthy();
      expect(within(fellowSection).queryByRole("img")).toBeNull();

      await user.click(
        within(brevilleSection).getByRole("button", {
          name: "Increase quantity for Breville Bambino Plus",
        }),
      );
      await waitFor(() => expect(updatedCalls).toEqual([{ item_id: "item-1", quantity: 2 }]));
      expect(within(dialog).getByText("14-day chat cart · 4 items")).toBeTruthy();

      await user.click(within(brevilleSection).getByRole("button", { name: "Checkout" }));
      await waitFor(() =>
        expect(checkoutCalls[0]).toMatchObject({
          session_id: "session-cart-1",
          store_domain: "breville.example",
          cancel: false,
        }),
      );
      expect(prompts).toEqual(["Checkout items at breville.example"]);
      expect(within(brevilleSection).getByText("Checkout in progress")).toBeTruthy();

      await user.click(within(brevilleSection).getByRole("button", { name: "Cancel checkout" }));
      await waitFor(() =>
        expect(checkoutCalls[1]).toMatchObject({
          store_domain: "breville.example",
          cancel: true,
        }),
      );

      // Push live cart.changed event for another item update via socket
      const [brevilleGroup, fellowGroup] = serverCart.groups;
      const fellowItem = fellowGroup?.items?.[0];
      if (!brevilleGroup || !fellowGroup || !fellowItem) {
        throw new Error("Expected both seeded store groups before socket push.");
      }
      const pushed = makeCart([
        brevilleGroup,
        {
          ...fellowGroup,
          items: [{ ...fellowItem, quantity: 5 }],
        },
      ]);
      act(() => {
        tellEach(fake.sockets, { type: "cart.changed", payload: { cart: pushed } });
      });
      await waitFor(() =>
        expect(within(dialog).getByText("14-day chat cart · 7 items")).toBeTruthy(),
      );

      await user.click(within(fellowSection).getByRole("button", { name: "Remove" }));
      await waitFor(() => expect(removedCalls).toEqual([{ item_id: "item-2" }]));

      await user.click(within(dialog).getByRole("button", { name: "Clear cart" }));
      await waitFor(() => expect(clearedCalls).toHaveLength(1));
      expect(within(dialog).getByText("Your cart is empty")).toBeTruthy();
      const [closeBtn] = within(dialog).getAllByRole("button", { name: "Close" });
      if (!closeBtn) throw new Error("Expected drawer close button.");
      await user.click(closeBtn);
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(screen.queryByRole("button", { name: /Open cart with/i })).toBeNull();
    } finally {
      client.close();
    }
  });
});
