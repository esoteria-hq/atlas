// What a card and a meeting are worth, as the engine works it out from the Rolodex's deals: a card
// carrying a value shows its figure and its book as the tag on its top line, which opens what it
// rests on, how it was worked out and where the amount was read; one without is an Answer and shows
// no figure.
// Needs you and Home say the dollars in play, a figure in another currency on its own and never
// added to dollars; meeting views carry no monetary figure.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, Meeting, Worth } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openCard, openMainWindow, railTo, rowOf } from "./open-main-window";

const NOW = new Date(2026, 9, 10, 8);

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
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["priya@acme.com"],
    cc: [],
    bcc: [],
    subject: "Pilot",
    body: "Hi Priya,\n\nThe pilot plan is attached.\n\nRowan",
    thread_id: null,
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  value: PILOT,
  proposed_at: NOW.getTime() / 1000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const LUNCH: ApprovalCard = {
  ...EMAIL,
  id: "card-lunch",
  summary: "Email to dana@umbrella.com: Lunch",
  value: null,
  proposed_at: NOW.getTime() / 1000 - 180,
};

const CARDS: ApprovalCard[] = [
  EMAIL,
  {
    ...EMAIL,
    id: "card-renewal",
    summary: "Email to sam@globex.com: Renewal",
    value: {
      ...PILOT,
      deal_id: "d_renewal",
      amount_cents: 2_250_000,
      book: "save",
      basis: "Globex renewal",
    },
    proposed_at: NOW.getTime() / 1000 - 60,
  },
  {
    ...EMAIL,
    id: "card-berlin",
    summary: "Email to jonas@kiel.de: Berlin",
    value: {
      ...PILOT,
      deal_id: "d_berlin",
      amount_cents: 1_200_000,
      currency: "EUR",
      basis: "Kiel Berlin office",
    },
    proposed_at: NOW.getTime() / 1000 - 120,
  },
  LUNCH,
];

function engineWith(cards: ApprovalCard[] = CARDS, meetings: Meeting[] = []) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  engine.calendar.accounts = [{ id: "rep", address: "rowan@example.com", provider: "google" }];
  engine.calendar.meetings = meetings;
  return engine;
}

/** The paragraph whose words match, however its figures are marked up. */
const line = (words: RegExp) =>
  screen.findByText(
    (_, element) => element?.tagName === "P" && words.test(element.textContent ?? ""),
  );

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("what a card is worth", () => {
  it("shows the deal behind a card as its tag, a label that opens nothing", async () => {
    const { user } = await openMainWindow({ engine: engineWith() });
    await railTo(user, /^Needs you/);
    const pilot = await openCard(user, "Email to priya@acme.com: Pilot");

    expect(pilot).toHaveTextContent("Grow: $40,000 Grow");
    // The tag sits at the end of the card's top line, above its heading.
    const tag = within(pilot).getByText("$40,000");
    expect(
      tag.compareDocumentPosition(within(pilot).getByRole("heading")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    // A label (the user, 2026-10-26): the tag opens nothing. How it was worked out is under the
    // card's Details, read only (R131): no Wrong?.
    expect(within(pilot).queryByRole("button", { name: /^Grow: / })).toBeNull();
    await user.click(tag);
    expect(within(pilot).getByText("HubSpot deal 18273645")).not.toBeVisible();
    await user.click(within(pilot).getByRole("button", { name: "Details" }));
    expect(within(pilot).getByText("HubSpot deal 18273645")).toBeVisible();
    expect(within(pilot).queryByText("Wrong?")).toBeNull();

    expect(await openCard(user, "Email to sam@globex.com: Renewal")).toHaveTextContent(
      "Save: $22,500 Save",
    );
    expect(await openCard(user, "Email to jonas@kiel.de: Berlin")).toHaveTextContent(
      "Grow: €12,000 Grow",
    );
    const lunch = await openCard(user, "Email to dana@umbrella.com: Lunch");
    expect(within(lunch).getByText("Answer")).toBeVisible();
    expect(within(lunch).queryByRole("button", { name: /^(Grow|Save):/ })).not.toBeInTheDocument();
    expect(lunch).not.toHaveTextContent("$");
  });

  it("totals the dollars in play on Needs you and Home, never adding another currency", async () => {
    const { user } = await openMainWindow({ engine: engineWith() });
    await railTo(user, /^Needs you/);

    expect(await line(/^Atlas is /)).toHaveTextContent(
      "Atlas is waiting on your yes for 4 things. $62,500 and €12,000 rides on them.",
    );
    const rows = within(screen.getByRole("region", { name: "What needs you" }));
    expect(
      rows.getByRole("button", { name: rowOf("Email to sam@globex.com: Renewal") }),
    ).toHaveTextContent("Save $22,500");

    // Home says the same count in the same words as Needs you, and one money line only: the
    // figure that waits on a yes is Needs you's (audit A21), and never "in play".
    await railTo(user, "Home");
    expect(
      await screen.findByText("Atlas is waiting on your yes for 4 things."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/rides on them/)).not.toBeInTheDocument();
  });

  it("a waiting card's line on Needs you opens it there, in place of the one that was open", async () => {
    const { user } = await openMainWindow({ engine: engineWith() });
    await railTo(user, /^Needs you/);
    const waiting = within(await screen.findByRole("region", { name: "What needs you" }));
    expect(waiting.getByRole("region", { name: "Email to priya@acme.com: Pilot" })).toBeVisible();

    await user.click(
      waiting.getByRole("button", { name: rowOf("Email to sam@globex.com: Renewal") }),
    );

    // Still Needs you: the renewal is open with its keys, and the pilot is a line of its own.
    expect(screen.getByRole("region", { name: "What needs you" })).toBeInTheDocument();
    const renewal = waiting.getByRole("region", { name: "Email to sam@globex.com: Renewal" });
    expect(within(renewal).getByRole("button", { name: /^Send$/ })).toBeInTheDocument();
    expect(
      waiting.getByRole("button", { name: rowOf("Email to priya@acme.com: Pilot") }),
    ).toBeInTheDocument();
  });

  it("counts a deal's figure once however many waiting cards reach it, and never calls the yeses deals", async () => {
    const crm: ApprovalCard = {
      ...EMAIL,
      id: "card-pilot-crm",
      summary: "Change Acme pilot in HubSpot",
      proposed_at: NOW.getTime() / 1000 - 30,
    };
    const { user } = await openMainWindow({ engine: engineWith([...CARDS, crm]) });
    await railTo(user, /^Needs you/);

    expect(await line(/^Atlas is /)).toHaveTextContent(
      "Atlas is waiting on your yes for 5 things. $62,500 and €12,000 rides on them.",
    );
  });

  it("says nothing is in play when no waiting card carries a figure", async () => {
    const { user } = await openMainWindow({ engine: engineWith([LUNCH]) });
    await railTo(user, /^Needs you/);

    expect(await line(/^Atlas is /)).toHaveTextContent("Atlas is waiting on your yes for 1 thing.");
    expect(screen.queryByText(/in play/)).not.toBeInTheDocument();
  });
});

describe("a meeting carries no money", () => {
  const meeting = (id: string, title: string, hour: number): Meeting => ({
    id,
    title,
    start: new Date(2026, 9, 10, hour).toISOString(),
    end: new Date(2026, 9, 10, hour, 30).toISOString(),
    attendees: ["rowan@example.com", "priya@acme.com"],
    transcript_state: "absent",
    brief_state: "absent",
    write_up_state: "absent",
  });
  const MEETINGS = [meeting("pilot", "Pilot review", 10), meeting("lunch", "Team lunch", 12)];

  it("keeps Home and Calendar meeting rows without money, even with someone on an open deal", async () => {
    const { user } = await openMainWindow({
      engine: engineWith([], MEETINGS),
      served: { meetings: "engine" },
    });
    await railTo(user, "Home");
    expect(await screen.findByRole("button", { name: /Pilot review/ })).not.toHaveTextContent("$");
    expect(screen.getByRole("button", { name: /Team lunch/ })).not.toHaveTextContent("$");

    await railTo(user, "Calendar");
    // Calendar also keeps informational meeting rows without money.
    const row = await screen.findByRole("button", {
      name: /Pilot review/,
      expanded: true,
    });
    expect(row).not.toHaveTextContent("$");
    expect(screen.getByRole("button", { name: /Team lunch/ })).not.toHaveTextContent("$");
  });
});
