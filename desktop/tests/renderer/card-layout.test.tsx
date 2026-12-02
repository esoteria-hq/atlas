// One card layout (GLOSSARY: Card layout; `.scratch/card-parity/issues/02-one-card-layout.md`):
// every card's top line names its app alone, a permission card's title asks once with no summary
// under it, the exact request folds under Details, a paused card's rule sits in a rule box, a
// warning is one grey line above the keys, and the main key's dot follows the card's worth (Grow cobalt, Save
// oxblood, none without a figure). Words from the design page.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, Worth } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { QUOTE_CARD } from "./fake-quotes";
import { openMainWindow, railTo, shownCard, cardOf } from "./open-main-window";

const NOW = Date.UTC(2026, 10, 2, 14, 14) / 1000;

const HELD: ApprovalCard = {
  id: "card-crm",
  session_id: "session-1",
  kind: "crm.change",
  account: "maya@northwind.io",
  summary: "Move the Acme opportunity from Proposal to Negotiation",
  heading: "Allow Atlas to update Acme pilot in HubSpot?",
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
  crm: {
    crm: "HubSpot",
    kind: "deal",
    record: "deal Acme pilot",
    name: "Acme pilot",
    changes: [{ field: "stage", label: "Stage", old: "Proposal", new: "Negotiation" }],
    note: null,
    stages: [],
  },
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW,
  click_only: false,
  yes_word: "Allow once",
  no_word: "Deny",
  always_allow: true,
};

/** The Needs you page showing `cards`, the first one open. */
async function shown(...cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  return { ...page, engine };
}

const cardNamed = (summary: string) => screen.findByRole("region", { name: cardOf(summary) });

/** An email that sends a file: it always asks. */
const ATTACHING: ApprovalCard = {
  ...HELD,
  id: "card-email",
  kind: "email.send",
  summary: "Email to priya@acme.com: Pilot",
  heading: "Send Priya the pilot plan",
  crm: null,
  email: {
    to: ["priya@acme.com"],
    cc: [],
    bcc: [],
    subject: "Pilot",
    body: "Hi Priya, the plan is attached.",
    thread_id: null,
    attached: [{ name: "plan.pdf", source: "file", size: 120 }],
  },
  yes_word: "Send",
  no_word: "Dismiss",
  always_allow: false,
};

describe("a card's warning", () => {
  it("says a held action's risk once, in grey above its keys", async () => {
    await shown({ ...HELD, risk: "This can't be undone." });

    const card = await cardNamed(HELD.summary);
    const warning = within(card).getByRole("list", { name: "Before you say yes" });
    expect(warning).toHaveTextContent("This can't be undone.");
    expect(warning).toHaveClass("text-ink-3");
    expect(warning).not.toHaveClass("text-warn");
    // Its description is its printed words alone (R28), never the risk a second time.
    expect(card).not.toHaveAccessibleDescription(/can't be undone/);
    expect(screen.getAllByText("This can't be undone.")).toHaveLength(1);
  });

  it("never says why a card always asks", async () => {
    await shown(ATTACHING);

    const card = await cardNamed(ATTACHING.summary);
    expect(card).not.toHaveAccessibleDescription(/always ask/i);
    expect(screen.queryByText("Attachments always ask.")).toBeNull();
    expect(within(card).queryByRole("list", { name: "Before you say yes" })).toBeNull();
  });

  it("says only its risk when it also always asks", async () => {
    // A campaign's risk already says it reaches everyone on its list.
    await shown({
      ...ATTACHING,
      risk: "This emails everyone on the list as soon as you allow it.",
    });

    const card = await cardNamed(ATTACHING.summary);
    expect(within(card).getByRole("list", { name: "Before you say yes" })).toHaveTextContent(
      "This emails everyone on the list as soon as you allow it.",
    );
    expect(screen.queryByText("Attachments always ask.")).toBeNull();
  });
});

describe("the money caption", () => {
  const MONEY = "Money leaves your account, so it always asks.";

  it("isn't said even on a card the engine says pays: why a card asks is never said", async () => {
    // The engine's `charge` is what a card pays (its passkey names it); a quote pays from the
    // Atlas balance. Its amount and its passkey say so already (the user, 2026-11-06: each thing
    // said once; docs/adr/2026-11-06-cards-say-each-thing-once.md).
    const quote: ApprovalCard = {
      ...QUOTE_CARD,
      charge: { shop: "Atlas", amount: "Up to $5.00", method: "Your Atlas balance" },
    };
    await shown(quote);

    await cardNamed(quote.summary);
    expect(screen.queryByText(MONEY)).toBeNull();
  });

  it("isn't said on a money app's change that moves no money", async () => {
    // A memo on an expense goes on the user's click alone, but nothing is paid.
    const memo: ApprovalCard = {
      ...HELD,
      id: "card-memo",
      kind: "finance.write",
      summary: "Set the memo on NOBU MALIBU",
      crm: null,
      finance: {
        app: "Brex",
        action: "memo_set",
        lines: [{ label: "New memo", value: "Dinner with Acme" }],
        money: null,
        warnings: [],
        outcome: null,
      },
      click_only: true,
      charge: null,
      yes_word: "Save memo",
      no_word: "Dismiss",
      always_allow: false,
    };
    await shown(memo);

    await cardNamed(memo.summary);
    expect(screen.queryByText(MONEY)).toBeNull();
  });
});

describe("a website's Pay card", () => {
  const CHARGE = { shop: "billing.northwind.example", amount: "$1,200", method: "Not known" };
  const PAY: ApprovalCard = {
    ...HELD,
    id: "card-pay",
    kind: "browser.send",
    account: "billing.northwind.example",
    summary: "Pay the Northwind renewal",
    heading: "Pay the Northwind renewal",
    crm: null,
    browser: {
      url: "https://billing.northwind.example/renewal",
      site: "billing.northwind.example",
      title: "Northwind billing",
      button: "Pay $1,200",
      fields: [],
    },
    click_only: true,
    charge: CHARGE,
    yes_word: "Pay $1,200",
    no_word: "Discard",
    always_allow: false,
  };

  it("shows the page's total beside the button's amount when the engine says it differs", async () => {
    await shown({ ...PAY, charge: { ...CHARGE, total: "$1,296.00" } });

    const card = await cardNamed(PAY.summary);
    expect(within(card).getByText("Page total").nextElementSibling).toHaveTextContent("$1,296.00");
    expect(within(card).getByText("Amount").nextElementSibling).toHaveTextContent("$1,200");
  });

  it("shows no page total when the engine names none", async () => {
    await shown(PAY);

    const card = await cardNamed(PAY.summary);
    expect(within(card).queryByText("Page total")).toBeNull();
  });

  // Live 2026-11-25 such a card offered Pay now, and only its press said it couldn't go.
  it("says up front why a Pay of no amount Atlas could read can't go, and offers no Pay", async () => {
    const unread =
      "Atlas couldn't read how much this pays, so you can pay it on the page yourself.";
    await shown({
      ...PAY,
      charge: { ...CHARGE, amount: "Not known", refused: unread },
      yes_word: "Pay now",
    });

    const card = await cardNamed(PAY.summary);
    expect(card).toHaveTextContent(unread);
    expect(card).not.toHaveTextContent("Not known");
    expect(within(card).queryByRole("button", { name: "Pay now" })).toBeNull();
    expect(within(card).getByRole("button", { name: "Not now" })).toBeVisible();
    expect(within(card).getByRole("button", { name: "Discard" })).toBeVisible();
  });

  // Live 2026-11-25 "Cancel subscription" read as a payment of "Not known".
  it("reads a cancel as a cancel, with no amount, page total or way to pay", async () => {
    const cancel = "Cancel the Northwind subscription";
    await shown({
      ...PAY,
      summary: cancel,
      heading: cancel,
      charge: { ...CHARGE, amount: "Not known", cancels: true },
      yes_word: "Cancel subscription",
    });

    const card = await cardNamed(cancel);
    for (const row of ["Amount", "Page total", "Pay with"])
      expect(within(card).queryByText(row)).toBeNull();
    expect(card).not.toHaveTextContent("Not known");
    expect(within(card).getByText("Shop").nextElementSibling).toHaveTextContent(CHARGE.shop);
    expect(within(card).getByRole("button", { name: "Cancel subscription" })).toBeVisible();
  });
});

describe("a card's Details", () => {
  it("folds the exact request until the user opens it", async () => {
    const REQUEST: ApprovalCard = {
      ...HELD,
      id: "card-request",
      kind: "google.request",
      summary: "Share the Acme pilot plan with dana@acme.com",
      heading: "Allow Atlas to make changes in Google?",
      crm: null,
      request: {
        app: "Google",
        method_id: "drive.permissions.create",
        http_method: "POST",
        url: "https://www.googleapis.com/drive/v3/files/f-1/permissions",
        body: '{"role": "writer"}',
      },
      always_allow: false,
    };
    const { user } = await shown(REQUEST);

    const card = await cardNamed(REQUEST.summary);
    const url = within(card).getByText(/googleapis\.com\/drive/);
    expect(url).not.toBeVisible();

    // A button, so a keyboard and a screen reader reach it by its name.
    const details = within(card).getByRole("button", { name: /details/i });
    expect(details).toHaveAttribute("aria-expanded", "false");
    await user.click(details);

    expect(details).toHaveAttribute("aria-expanded", "true");
    expect(url).toBeVisible();
    expect(within(card).getByText('{"role": "writer"}')).toBeVisible();
  });
});

describe("the fields that don't decide the yes (FIX-SPEC-R5 R8)", () => {
  const INVITE: ApprovalCard = {
    ...HELD,
    id: "card-invite",
    kind: "calendar.change",
    summary: "Invite elena@contoso.com: Contoso expansion",
    heading: "Invite Elena Ruiz to Contoso expansion",
    crm: null,
    calendar: {
      action: "create",
      title: "Contoso expansion",
      start: "2026-11-12T15:00:00Z",
      end: "2026-11-12T15:30:00Z",
      attendees: ["elena@contoso.com"],
      location: "",
      description: "Walk through the expansion terms.",
      response: null,
      conference: true,
    },
    yes_word: "Book",
    no_word: "Discard",
    always_allow: false,
  };

  it("keeps When, Guests and the note's line in sight; the call folds under Details on the keys' line", async () => {
    const { user } = await shown(INVITE);
    const card = await cardNamed(INVITE.summary);
    const field = (label: string) => card.querySelector(`[data-field="${label}"]`);
    expect(field("When")).toBeVisible();
    expect(field("Guests")).toBeVisible();
    expect(field("Call")).not.toBeVisible();
    // The note reaches the guests: its line is in sight (R38).
    expect(field("Notes")).toBeVisible();

    const details = within(card).getByRole("button", { name: "Details" });
    expect(details).toHaveAttribute("aria-expanded", "false");
    // On the keys' line, left of them: the fold costs the card no line.
    expect(details.closest("div.ml-auto")).toBeNull();
    expect(details.parentElement?.parentElement).toBe(
      within(card).getByRole("button", { name: "Book" }).closest("div.ml-auto")?.parentElement,
    );
    // Opening it puts the folded fields under the body, over the keys: nothing above moves.
    const when = field("When") as HTMLElement;
    await user.click(details);
    expect(details).toHaveAttribute("aria-expanded", "true");
    expect(field("Call")).toBeVisible();
    expect(
      when.compareDocumentPosition(field("Call") as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("keeps the field a CRM change changes in sight, folding only its note", async () => {
    await shown({
      ...HELD,
      crm: { ...(HELD.crm as NonNullable<ApprovalCard["crm"]>), note: "From the call." },
    });
    const card = await cardNamed(HELD.summary);
    expect(card.querySelector('[data-field="Stage"]')).toBeVisible();
    expect(card.querySelector('[data-field="Note"]')).not.toBeVisible();
  });
});

describe("a permission card's title", () => {
  it("asks the question once, with no summary under it", async () => {
    await shown(HELD);

    const card = await cardNamed(HELD.summary);
    expect(
      within(card).getByRole("heading", { name: "Allow Atlas to update Acme pilot in HubSpot?" }),
    ).toBeVisible();
    expect(within(card).queryByText(HELD.summary)).toBeNull();
  });
});

const RULE = "Updating opportunity stages in Salesforce";

const REVIEWED: ApprovalCard = {
  ...HELD,
  id: "card-review",
  kind: "auto_review.action",
  heading: "Allow Atlas to make changes in Salesforce?",
  crm: null,
  auto_review: {
    reason: "Nobody asked to move this deal.",
    rule: RULE,
    review_failed: false,
    app: "Salesforce",
    lines: [{ label: "Stage", value: "Negotiation" }],
  },
};

describe("an Auto Review card in the layout", () => {
  it("names only its app on its top line", async () => {
    await shown(REVIEWED);

    const card = await cardNamed(REVIEWED.summary);
    expect(within(card).getByText("Salesforce")).toBeVisible();
    expect(within(card).queryByText(/Auto Review/)).toBeNull();
  });

  it("shows the action itself, and no rule box while it waits", async () => {
    await shown(REVIEWED);

    const card = await cardNamed(REVIEWED.summary);
    expect(
      within(card).queryByRole("region", { name: cardOf("Adding to your Allow rules") }),
    ).toBeNull();
    expect(within(card).queryByText(RULE)).toBeNull();
    expect(within(card).getByText("Negotiation")).toBeVisible();
    expect(within(card).queryByText("Details")).toBeNull();
  });

  it("shows the user's own Ask first rule that paused it in the rule box", async () => {
    const ask = "Ask me before closing any deal.";
    await shown({
      ...REVIEWED,
      auto_review: REVIEWED.auto_review && { ...REVIEWED.auto_review, rule: null },
      paused_by_rule: ask,
    });

    const card = await cardNamed(REVIEWED.summary);
    expect(
      within(card).getByRole("region", { name: cardOf("Paused by your Ask first rule") }),
    ).toHaveTextContent(ask);
  });
});

const DEAL: Worth = {
  deal_id: "deal-acme",
  amount_cents: 2_250_000,
  currency: "USD",
  book: "grow",
  basis: "Acme pilot",
  how: "Acme's open deal, $22,500 at Proposal",
  source: "HubSpot deal 18273645",
  by: "atlas",
};

describe("a card's main key", () => {
  // The main key is always black: its dot is the worth's colour, and there is none without a
  // figure (data-variant: yes is the cobalt dot, save the oxblood one, primary no dot).
  it.each([
    ["a Grow card", { ...DEAL }, "yes"],
    ["a Save card", { ...DEAL, book: "save" as const }, "save"],
    ["a card with no figure", null, "primary"],
  ])("on %s wears its book's dot", async (_, value, variant) => {
    await shown({ ...HELD, value });

    const card = await cardNamed(HELD.summary);
    expect(within(card).getByRole("button", { name: "Allow once" })).toHaveAttribute(
      "data-variant",
      variant,
    );
    expect(within(card).getByRole("button", { name: "Deny" })).not.toHaveAttribute(
      "data-variant",
      variant,
    );
  });

  it("follows the worth of the work on a card of Atlas's own work", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "pilot-stuck",
      {
        title: "Atlas can't read the pilot thread",
        needs_you: true,
        stuck_reason: "Gmail stopped letting Atlas read the thread.",
        stuck_fix: "try_again",
        worth: { ...DEAL, book: "save" },
      },
      { status: "failed" },
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const stuck = within(await shownCard("Atlas can't read the pilot thread"));
    expect(stuck.getByRole("button", { name: "Try again" })).toHaveAttribute(
      "data-variant",
      "save",
    );
  });
});
