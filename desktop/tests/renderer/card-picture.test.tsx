// A card's picture (a website card's page, a paid purchase's confirmation) is read again when the
// card shows again: a picture the engine had no answer for at first shows once it lands, and a
// view that reads pictures another way gets its own answer.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { FinancePurchase } from "../../src/contract/generated";
import { type FetchPicture, PictureContext } from "../../src/renderer/app/approvals";
import { PurchaseShown } from "../../src/renderer/app/approvals/FinanceCard";

const PURCHASE: FinancePurchase = {
  provider: "link",
  app: "Link",
  item: "Conference ticket",
  merchant: "SaaStr",
  site: "saastr.com",
  amount: { amount_minor: 49900, currency: "USD", display: "$499.00" },
  lines: [],
  card: "Visa ending 4242",
  pay_with: ["Visa ending 4242"],
  status: "Paid.",
  test: false,
  outcome: "Your ticket is booked.",
  confirmation: "Order 1234 confirmed.",
};

function shown(queries: QueryClient, fetchPicture: FetchPicture) {
  return render(
    <QueryClientProvider client={queries}>
      <PictureContext.Provider value={fetchPicture}>
        <PurchaseShown cardId="card-1" purchase={PURCHASE} paid />
      </PictureContext.Provider>
    </QueryClientProvider>,
  );
}

describe("a card's picture", () => {
  it("shows once it lands, when the card shows again after a read that had none", async () => {
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const fetchPicture = vi
      .fn<FetchPicture>()
      .mockResolvedValueOnce(null)
      .mockResolvedValue("CONFIRMATION");
    const first = shown(queries, fetchPicture);
    await waitFor(() => expect(fetchPicture).toHaveBeenCalledTimes(1));
    first.unmount();

    shown(queries, fetchPicture);

    expect(await screen.findByAltText("The confirmation page")).toHaveAttribute(
      "src",
      "data:image/jpeg;base64,CONFIRMATION",
    );
  });

  it("is read through the view's own fetch, not another view's answer", async () => {
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const first = shown(queries, async () => null);
    await waitFor(() => expect(queries.isFetching()).toBe(0));
    first.unmount();

    shown(queries, async () => "ANOTHER-VIEW");

    expect(await screen.findByAltText("The confirmation page")).toHaveAttribute(
      "src",
      "data:image/jpeg;base64,ANOTHER-VIEW",
    );
  });
});
