// The user's own figure on a card (approval.value).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, Book, Worth } from "../../src/contract/generated";
import { titleOf } from "../../src/renderer/app/approvals/card-view-parts";
import { $heard, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { openMainWindow, railTo, undoRunsOut } from "./open-main-window";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const PILOT: Worth = {
  deal_id: "d_pilot",
  amount_cents: 4_000_000,
  currency: "USD",
  book: "grow",
  basis: "Acme pilot",
  how: "Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on 3 Oct",
  source: "HubSpot deal 18273645",
  by: "atlas",
};

const EMAIL: ApprovalCard = {
  id: "card-pilot",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to priya@acme.com: Pilot",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "email.send",
    email: {
      to: ["priya@acme.com"],
      cc: [],
      bcc: [],
      subject: "Pilot",
      body: "Hi Priya,\n\nThe pilot plan is attached.\n\nRowan",
      thread_id: null,
    },
  },
  value: PILOT,
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const LUNCH: ApprovalCard = {
  ...EMAIL,
  id: "card-lunch",
  summary: "Email to sam@globex.com: Lunch",
  value: null,
  proposed_at: NOW - 600,
};

async function approvalsWith(cards: ApprovalCard[], keys?: FakeKeys) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine, ...(keys !== undefined ? { keys } : {}) });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("region", cards[0] ? { name: titleOf(cards[0]) } : undefined);
  const say = (
    words: string,
    amount: number,
    book: Book | null,
    currency: string | null = null,
  ) => {
    engine.reader.reads(words, { verb: "value", amount, currency, book });
    return page.say(words);
  };
  return { ...page, engine, say, speak: page.say };
}

const region = (name: string) => screen.getByRole("region", { name });

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $heard.set({});
});

describe("the rep's own figure", () => {
  it("“it's worth 30k US dollars” over the lit card sets it at once, even on an answer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say } = await approvalsWith([LUNCH]);
    const card = region(LUNCH.summary);

    expect(await say("it's worth 30k US dollars", 30_000, null, "USD")).toMatchObject({
      kind: "acted",
      notice: "Setting it to $30,000.",
    });
    await undoRunsOut();
    await waitFor(() => expect(card).toHaveTextContent("Grow: $30,000 Grow · You said"));
    expect(engine.cardValues.said).toEqual([
      { approval_id: LUNCH.id, amount_cents: 3_000_000, currency: "USD" },
    ]);
    expect(engine.decisions).toMatchObject([]);
  });

  it("a figure said with no currency takes the deal's own", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say } = await approvalsWith([EMAIL]);
    const card = region(EMAIL.summary);

    expect(await say("it's worth 30k", 30_000, null)).toMatchObject({
      kind: "acted",
      notice: "Setting it to 30,000.",
    });
    await undoRunsOut();

    await waitFor(() => expect(card).toHaveTextContent("Grow: $30,000 Grow · You said"));
    expect(engine.cardValues.said).toEqual([{ approval_id: EMAIL.id, amount_cents: 3_000_000 }]);
  });

  it("a figure said with no currency on a card with no deal asks which currency", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { say } = await approvalsWith([LUNCH]);

    await say("it's worth 200 dollars", 200, null);
    await undoRunsOut();

    expect(
      await within(region(LUNCH.summary)).findByText(
        /^Atlas couldn't set your figure\. Which currency/,
      ),
    ).toBeInTheDocument();
  });

  it("“forget my figure” over a card carrying the user's figure puts Atlas's back", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say, speak } = await approvalsWith([EMAIL]);
    const card = region(EMAIL.summary);
    await say("it's worth 30k", 30_000, null);
    await waitFor(() => expect(card).toHaveTextContent("Grow: $30,000 Grow · You said"));

    engine.reader.reads("forget my figure", { verb: "forget_figure" });
    expect(await speak("forget my figure")).toMatchObject({
      kind: "acted",
      notice: "Forgetting your figure.",
      short: "Forgetting your figure.",
    });

    await waitFor(() => expect(card).toHaveTextContent("Grow: $40,000"));
    expect(card).not.toHaveTextContent("You said");
    expect(engine.cardValues.said.at(-1)).toEqual({ approval_id: EMAIL.id, amount_cents: null });
  });

  it("“forget my figure” over a card with Atlas's figure only is refused, and nothing is sent", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, speak } = await approvalsWith([EMAIL]);

    engine.reader.reads("forget my figure", { verb: "forget_figure" });
    expect(await speak("forget my figure")).toMatchObject({
      kind: "refused",
      notice: "No figure of yours on this card.",
    });
    await undoRunsOut();

    expect(engine.cardValues.said).toEqual([]);
  });

  it("“forget my figure” over a payment says a payment has no worth, and nothing is sent", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const purchase: ApprovalCard = {
      ...LUNCH,
      kind: "finance.buy",
      summary: "Buy SaaStr Annual 2027 ticket",
      body: {
        kind: "finance.buy",
        purchase: {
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
        },
      },
      charge: { shop: "SaaStr", amount: "$399.00", method: "Visa ending 4242" },
    };
    const { engine, speak } = await approvalsWith([purchase]);

    engine.reader.reads("forget my figure", { verb: "forget_figure" });
    expect(await speak("forget my figure")).toMatchObject({
      kind: "refused",
      notice: "A payment has no worth to set.",
    });
    await undoRunsOut();

    expect(engine.cardValues.said).toEqual([]);
  });

  it("a figure the engine refuses says why on the card", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const spend: ApprovalCard = {
      ...LUNCH,
      kind: "credits.spend",
      body: {
        kind: "credits.spend",
        spend: {
          app: "Apollo",
          action: "Get work emails",
          prospect_list: "Sustainability heads",
          count: 200,
          most: 200,
          unit: "people",
          credits_each: 1,
          estimated_credits: 200,
          balance: 1250,
          left_out: 0,
          warnings: [],
          outcome: null,
        },
      },
      value: null,
      click_only: true,
    };
    const { say } = await approvalsWith([spend]);

    await say("it's worth 30k", 30_000, null);
    await undoRunsOut();

    expect(
      await within(region(spend.summary)).findByText(
        "Atlas couldn't set your figure. A spend or a purchase has no worth to set.",
      ),
    ).toBeInTheDocument();
  });
});
