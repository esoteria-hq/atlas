// A waiting card says how long it is good for only when its time is real (V62): the moment its
// work set, or its Open item's deadline. The end of
// the working day every card has is never said.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { endsWords } from "../../src/shared/card-outcome";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";
import { cardOf } from "./open-main-window";

const BUY: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "finance.buy",
  account: "priya@acme.com",
  summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with your Ramp Agent Card",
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
  purchase: {
    provider: "ramp",
    app: "Ramp",
    item: "SaaStr Annual 2027 ticket",
    merchant: "SaaStr",
    site: "https://saastr.example",
    amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
    lines: [{ label: "1 x SaaStr Annual 2027 ticket", value: "$399.00" }],
    card: "Ramp Agent Card (Events)",
    pay_with: ["Ramp Agent Card (Events)"],
    status: null,
    test: false,
    outcome: null,
    confirmation: null,
  },
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Buy",
  place: "approvals",
  category: "answer",
};

async function shown(card: ApprovalCard) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Buy me a SaaStr ticket{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "finance_buy", {});
    run.toolComplete("call-1", "finance_buy", true, "Proposed.");
    run.proposeCard("call-1", { ...structuredClone(card), session_id: run.sessionId });
    run.complete("It's waiting for your Buy.");
  });
  return screen.getByRole("region", { name: cardOf(card.summary) });
}

// Wed 18 Nov 2026, 13:00 UTC.
const NOW = Date.UTC(2026, 10, 18, 13, 0);
const AT = (hours: number) => (NOW + hours * 3_600_000) / 1000;

describe("a waiting card's end", () => {
  it("is the work's own moment, in its words, on the user's clock", () => {
    expect(endsWords({ at: AT(3), why: "before the 16:00 slot", by: "own" }, NOW, "UTC")).toBe(
      "Good until 4 pm: before the 16:00 slot.",
    );
  });

  it("is its deadline, from tomorrow on with the day", () => {
    expect(
      endsWords({ at: AT(28), why: "its Open item's deadline", by: "deadline" }, NOW, "UTC"),
    ).toBe("Good until tomorrow at 5 pm: its deadline.");
  });

  it("is said above the card's keys when the card has one, and not at all when it doesn't", async () => {
    const until = {
      at: Date.now() / 1000 + 3600,
      why: "before the SaaStr sale ends",
      by: "own" as const,
    };
    expect(await shown({ ...BUY, ends: until })).toHaveTextContent(
      /Good until .*: before the SaaStr sale ends\./,
    );
  });

  it("says nothing on a card with no end of its own", async () => {
    expect(await shown(BUY)).not.toHaveTextContent("Good until");
  });
});
