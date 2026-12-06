// The purchase card, in the chat: something bought on a checkout Atlas filled, titled with the item
// and amount, with the card paying and the other cards the user could pay with. Paid with
// Link it waits for the user in Link, so it has Cancel and no Approve, and its status line follows
// Link to Paid (with what the site said and its picture) or to why nothing was charged. Paid with
// the Ramp Agent Card it waits for the user's Buy, with Deny beside it. Once paid, a receipt
// card follows under the reply: the item, what was paid with which card, the order the site named
// and Open receipt to its page, with the purchase card's worth; a purchase not paid has none.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, FinancePurchase, Worth } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { cardOf } from "./open-main-window";

const TICKET: FinancePurchase = {
  provider: "link",
  app: "Link",
  item: "SaaStr Annual 2027 ticket",
  merchant: "SaaStr",
  site: "https://saastr.example",
  amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
  lines: [{ label: "1 x SaaStr Annual 2027 ticket", value: "$399.00" }],
  card: "Visa ending 4242",
  pay_with: ["Visa ending 4242"],
  status: "Waiting for you in Link",
  test: false,
  outcome: null,
  confirmation: null,
};

const CARD: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "finance.buy",
  account: "maya@acme.com",
  summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with Visa ending 4242",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  browser: null,
  spend: null,
  app_action: null,
  campaign: null,
  app_launch: null,
  finance: null,
  purchase: TICKET,
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Buy",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: cardOf(CARD.summary) });

const RAMP_TICKET: FinancePurchase = {
  ...TICKET,
  provider: "ramp",
  app: "Ramp",
  card: "Ramp Agent Card (Software)",
  pay_with: ["Ramp Agent Card (Software)", "Visa ending 4242"],
  status: null,
};

const RAMP_CARD: ApprovalCard = {
  ...CARD,
  account: "priya@acme.com",
  summary:
    "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with your Ramp Agent Card (Software)",
  purchase: RAMP_TICKET,
};

async function proposed(engine: FakeEngine, proposing: ApprovalCard = CARD) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Buy me a SaaStr ticket{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "finance_buy", {});
    run.toolComplete("call-1", "finance_buy", true, "Proposed: waiting for the rep in Link.");
    run.proposeCard("call-1", { ...structuredClone(proposing), session_id: run.sessionId });
    run.complete("It's waiting for you in Link.");
  });
  return { ...opened, run };
}

describe("the purchase card", () => {
  it("is titled with the item and amount, shows the Link card, and waits for the user in Link", async () => {
    await proposed(new FakeEngine());

    expect(card()).toHaveTextContent(/^Link/);
    expect(within(card()).getByRole("heading")).toHaveTextContent(
      "SaaStr Annual 2027 ticket · $399.00",
    );
    expect(card()).not.toHaveTextContent("With Link, maya@acme.com");
    expect(card()).not.toHaveTextContent("Item SaaStr");
    expect(card()).not.toHaveTextContent("https://saastr.example");
    expect(card()).toHaveTextContent("Card Visa ending 4242");
    expect(within(card()).getByRole("status")).toHaveTextContent("Waiting for you in Link");
    expect(card()).not.toHaveTextContent("Pay with");
  });

  it("has Cancel instead of Approve, which cancels it", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(within(card()).queryByRole("button", { name: "Buy" })).toBeNull();
    await user.click(within(card()).getByRole("button", { name: "Cancel" }));

    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "dismiss", by: "pressed" },
    ]);
  });

  it("follows Link to Paid, with what the site said and its picture", async () => {
    const engine = new FakeEngine();
    await proposed(engine);
    engine.pictures.set("card-1", "Y29uZmlybWVk");

    await engineDoes(() =>
      engine.movePurchase("card-1", "sending", {
        status: "Allowed in Link: paying on the site",
      }),
    );
    expect(within(card()).getByRole("status")).toHaveTextContent(
      "Allowed in Link: paying on the site",
    );
    await engineDoes(() =>
      engine.movePurchase("card-1", "sent", {
        status: "Paid",
        outcome: "Paid $399.00 at SaaStr with Link's one-time card ending 1984: Order confirmed.",
        confirmation: "Order SA-1234 confirmed",
      }),
    );

    expect(within(card()).getByRole("status")).toHaveTextContent("Bought");
    await openSettled(card());
    expect(card()).toHaveTextContent("Paid");
    expect(card()).toHaveTextContent("Order confirmed.");
    await waitFor(() =>
      expect(within(card()).getByRole("img", { name: "The confirmation page" })).toBeVisible(),
    );
  });

  it("follows Link to Denied, with nothing left to press", async () => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() =>
      engine.movePurchase(
        "card-1",
        "failed",
        { status: "Denied in Link" },
        "You denied it in Link. Nothing was charged.",
      ),
    );

    expect(within(card()).getByRole("status")).toHaveTextContent(
      "Didn't buyYou denied it in Link. Nothing was charged.",
    );
    await openSettled(card());
    expect(card()).toHaveTextContent("Denied in Link");
    expect(within(card()).queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("paid with the Ramp Agent Card, shows Pay with and waits for Buy with no line above it", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, RAMP_CARD);
    const ramp = screen.getByRole("region", { name: cardOf(RAMP_CARD.summary) });

    expect(ramp).toHaveTextContent(/^Ramp/);
    expect(ramp).not.toHaveTextContent("With Ramp, priya@acme.com");
    expect(ramp).toHaveTextContent("Card Ramp Agent Card (Software)");
    expect(ramp).toHaveTextContent(
      "Pay with Ramp Agent Card (Software) · Visa ending 4242: ask Atlas to pay with another.",
    );
    expect(within(ramp).queryByRole("status")).toBeNull();
    expect(ramp).not.toHaveTextContent("Waiting for you");
    expect(within(ramp).queryByRole("button", { name: "Cancel" })).toBeNull();
    expect(within(ramp).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(within(ramp).getByRole("button", { name: "Deny" })).toBeVisible();
    await user.click(within(ramp).getByRole("button", { name: "Buy" }));

    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("once paid, a receipt card follows with the item, what paid, the order and Open receipt", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, { ...RAMP_CARD, value: SAVING });
    const ramp = screen.getByRole("region", { name: cardOf(RAMP_CARD.summary) });
    await user.click(within(ramp).getByRole("button", { name: "Buy" }));

    await engineDoes(() =>
      engine.movePurchase("card-1", "sent", {
        status: "Paid",
        receipt: { paid_with: "Ramp ·· 5678", order: "GNG-20931", page: ORDER_PAGE },
      }),
    );

    const receipt = screen.getByRole("region", { name: cardOf("Receipt") });
    expect(receipt).toHaveTextContent(/^Receipt/);
    expect(receipt).toHaveTextContent("$1,200 Save");
    expect(within(receipt).getByRole("heading")).toHaveTextContent("SaaStr Annual 2027 ticket");
    expect(receipt).toHaveTextContent("Paid $399.00 · Ramp ·· 5678 · Order GNG-20931");
    expect(within(receipt).getByRole("link", { name: "Open receipt" })).toHaveAttribute(
      "href",
      ORDER_PAGE,
    );
    // Under the purchase card's settled line.
    const settled = screen.getByRole("region", { name: cardOf(RAMP_CARD.summary) });
    expect(within(settled).getByRole("status")).toHaveTextContent("Bought");
    expect(
      settled.compareDocumentPosition(receipt) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("says only what the engine knows: no order, and no Open receipt without a page", async () => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() =>
      engine.movePurchase("card-1", "sent", {
        status: "Paid",
        receipt: { paid_with: "Visa ·· 4242", order: null, page: null },
      }),
    );

    const receipt = screen.getByRole("region", { name: cardOf("Receipt") });
    expect(receipt).toHaveTextContent("Answer");
    expect(within(receipt).getByText("Paid $399.00 · Visa ·· 4242")).toBeVisible();
    expect(receipt).not.toHaveTextContent("Order");
    expect(within(receipt).queryByRole("link")).toBeNull();
  });

  it.each([
    ["failed", "The site declined the card: Your card was declined. Nothing was charged."],
    ["unknown", "Atlas can't tell whether the purchase went through."],
  ] as const)("a purchase that %s shows no receipt", async (status, problem) => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() => engine.movePurchase("card-1", status, { status: "Not paid" }, problem));

    expect(card()).toHaveTextContent(problem);
    expect(screen.queryByRole("region", { name: cardOf("Receipt") })).toBeNull();
  });
});

const ORDER_PAGE = "https://saastr.example/orders/GNG-20931";

/** What the purchase saves: the receipt wears the same worth. */
const SAVING: Worth = {
  deal_id: null,
  amount_cents: 120_000,
  currency: "USD",
  book: "save",
  basis: "SaaStr ticket",
  how: "The early-bird price",
  source: null,
  by: "atlas",
};
