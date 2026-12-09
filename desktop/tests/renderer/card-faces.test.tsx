// What each kind of card says, checked against what it does.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { hear, undoHeard, UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openCard, openMainWindow, railTo, cardOf } from "./open-main-window";

const BASE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "calendar.change",
  account: "rowan@example.com",
  summary: "The card",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "tool.action", tool_action: { app: "Atlas", lines: [] } },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Update",
  place: "approvals",
  category: "answer",
};

const MEETING = {
  action: "update" as const,
  title: "Pilot review",
  start: "2026-10-16T21:00:00Z",
  end: "2026-10-16T21:30:00Z",
  attendees: ["priya@acme.com"],
  location: "",
  description: "",
  response: null,
};

async function shown(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  return { ...page, engine };
}

const cardNamed = (summary: string) => screen.getByRole("region", { name: cardOf(summary) });

describe("a calendar card", () => {
  it("says what an update changes, and who it takes off", async () => {
    await shown([
      {
        ...BASE,
        summary: "Move Pilot review",
        body: {
          kind: "calendar.change",
          calendar: {
            ...MEETING,
            title: "Pilot review, final",
            removed: ["raj@acme.com"],
            before: {
              title: "Pilot review",
              start: "2026-10-15T21:00:00Z",
              end: "2026-10-15T21:30:00Z",
              location: "Room 4",
            },
          },
        },
      },
    ]);
    const update = cardNamed("Move Pilot review");

    expect(update).toHaveTextContent("Renamed to Pilot review, final");
    expect(update).not.toHaveTextContent("Change to a meeting");
    expect(update).toHaveTextContent(/When .* → .*/);
    expect(update.querySelector("s")).toHaveTextContent(/Oct 15|Oct 16/);
    expect(update).toHaveTextContent("Taken off raj@acme.com");
    expect(update).toHaveTextContent("Where none (was Room 4)");
  });

  it("folds the user's day around a new meeting under Your day, the meeting in its place", async () => {
    const { user } = await shown([
      {
        ...BASE,
        summary: "Book Acme pricing",
        yes_word: "Book",
        body: {
          kind: "calendar.change",
          calendar: {
            ...MEETING,
            action: "create",
            title: "Acme pricing",
            start: "2026-10-13T15:00:00-04:00",
            end: "2026-10-13T15:30:00-04:00",
            zone: "America/New_York",
            day: [
              {
                title: "Pipeline review",
                start: "2026-10-13T10:00:00-04:00",
                end: "2026-10-13T10:30:00-04:00",
                all_day: false,
              },
              {
                title: "Northwind demo",
                start: "2026-10-13T16:00:00-04:00",
                end: "2026-10-13T17:00:00-04:00",
                all_day: false,
              },
            ],
          },
        },
      },
    ]);

    const card = within(cardNamed("Book Acme pricing"));
    expect(card.queryByRole("list", { name: "Your day" })).toBeNull();
    await user.click(card.getByRole("button", { name: "Your day" }));
    const day = card.getByRole("list", { name: "Your day" });
    expect(
      within(day)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "10:00 am to 10:30 am Pipeline review",
      "3:00 pm to 3:30 pm Acme pricing (this meeting)",
      "4:00 pm to 5:00 pm Northwind demo",
    ]);
  });

  it("shows an all-day event by its days", async () => {
    await shown([
      {
        ...BASE,
        summary: "Cancel Offsite",
        body: {
          kind: "calendar.change",
          calendar: {
            ...MEETING,
            action: "cancel",
            title: "Offsite",
            start: "2026-10-15T00:00:00Z",
            end: "2026-10-17T00:00:00Z",
            all_day: true,
          },
        },
      },
    ]);

    const when = /When (.*?)Guests/.exec(cardNamed("Cancel Offsite").textContent ?? "")?.[1];
    expect(when).toMatch(/^\w{3}, Oct 15 to \w{3}, Oct 16$/);
  });

  it("names the zone of every time, and shows another zone the change concerns beside it", async () => {
    const { user } = await shown([
      {
        ...BASE,
        summary: "Move Welcome",
        body: {
          kind: "calendar.change",
          calendar: {
            ...MEETING,
            title: "Welcome",
            start: "2026-11-02T14:15:00Z",
            end: "2026-11-02T14:45:00Z",
            zone: "America/New_York",
            other_zone: "America/Los_Angeles",
            before: {
              title: "Welcome",
              start: "2026-11-02T17:15:00Z",
              end: "2026-11-02T17:45:00Z",
              location: "",
            },
          },
        },
      },
      {
        ...BASE,
        id: "card-2",
        summary: "Add Focus",
        body: {
          kind: "calendar.change",
          calendar: {
            ...MEETING,
            action: "create",
            title: "Focus",
            start: "2026-10-16T13:00:00Z",
            end: "2026-10-16T14:00:00Z",
            zone: "America/New_York",
          },
        },
      },
    ]);

    expect(await openCard(user, "Move Welcome")).toHaveTextContent(
      "When Mon, Nov 2, 12:15 pm to 12:45 pm EST (9:15 am to 9:45 am PST)" +
        " → Mon, Nov 2, 9:15 am to 9:45 am EST (6:15 am to 6:45 am PST)",
    );
    expect(await openCard(user, "Add Focus")).toHaveTextContent(
      "When Fri, Oct 16, 9:00 am to 10:00 am EDT",
    );
  });

  it("declining someone else's meeting says so in its title alone, and a cancel or an answer has no editor", async () => {
    const { user } = await shown([
      {
        ...BASE,
        summary: "Decline Vendor sync",
        body: {
          kind: "calendar.change",
          calendar: { ...MEETING, action: "cancel", title: "Vendor sync", declines: true },
        },
      },
    ]);
    const decline = cardNamed("Decline Vendor sync");

    expect(within(decline).getByRole("heading", { name: "Decline Vendor sync" })).toBeVisible();
    expect(decline).not.toHaveTextContent("Decline meeting (its organizer is told)");
    expect(within(decline).queryByRole("button", { name: "Edit" })).toBeNull();
    await user.click(within(decline).getByText("priya@acme.com"));
    expect(within(decline).queryByRole("textbox")).toBeNull();
  });
});

describe("a redrafted card", () => {
  it("says what changed in this revision and marks those fields as it is edited in place", async () => {
    await shown([
      {
        ...PRICING_DRAFT,
        summary: "Email to priya@acme.com: Pricing, shorter",
        body: {
          kind: "email.send",
          email: {
            to: ["priya@acme.com"],
            cc: [],
            bcc: [],
            subject: "Pricing, shorter",
            body: "Hi Priya, pricing.",
            thread_id: null,
          },
        },
        changed_in_revision: ["subject", "body"],
      },
    ]);
    const card = within(cardNamed("Email to priya@acme.com: Pricing, shorter"));

    expect(card.getByText("Changed in this revision: Subject, Body")).toBeVisible();
    expect(card.getByRole("textbox", { name: "Body" })).toHaveAccessibleDescription(
      "Changed in this revision",
    );
    expect(card.getByText("Pricing, shorter").closest("mark")).not.toBeNull();
    expect(card.getByText("priya@acme.com").closest("mark")).toBeNull();
  });

  it("names a changed file list by its card's label", async () => {
    await shown([
      {
        ...PRICING_DRAFT,
        summary: "Email to priya@acme.com: Pricing, no file",
        changed_in_revision: ["attachments"],
      },
    ]);
    const card = within(cardNamed("Email to priya@acme.com: Pricing, no file"));

    expect(card.getByText("Changed in this revision: Attached")).toBeVisible();
  });

  it("says nothing of a revision on a first draft", async () => {
    await shown([{ ...PRICING_DRAFT }]);
    const card = within(cardNamed(PRICING_DRAFT.summary));

    expect(card.queryByText(/Changed in this revision/)).toBeNull();
    expect(card.queryAllByRole("mark")).toEqual([]);
  });
});

describe("a money card", () => {
  it("shows the money a change involves, and its summary once", async () => {
    await shown([
      {
        ...BASE,
        kind: "finance.write",
        summary: "Set the memo on NOBU MALIBU",
        heading: "Set the memo on NOBU MALIBU",
        click_only: true,
        yes_word: "Save memo",
        body: {
          kind: "finance.write",
          finance: {
            app: "Brex",
            action: "memo_set",
            lines: [{ label: "Memo now", value: "" }],
            money: { amount_minor: 18450, currency: "USD", display: "$184.50" },
            warnings: [],
            outcome: null,
          },
        },
      },
    ]);
    const memo = cardNamed("Set the memo on NOBU MALIBU");

    expect(memo).toHaveTextContent("Money $184.50");
    expect(memo).not.toHaveTextContent("until you press Save memo");
    expect(memo).not.toHaveTextContent("Memo now");
    expect(within(memo).getAllByText("Set the memo on NOBU MALIBU")).toHaveLength(1);
  });

  it("holds its yes back when it costs more than the balance", async () => {
    await shown([
      {
        ...BASE,
        kind: "credits.spend",
        summary: "Get emails for 200 people",
        click_only: true,
        yes_word: "Spend credits",
        body: {
          kind: "credits.spend",
          spend: {
            app: "Apollo",
            action: "Get work emails",
            prospect_list: "Q4",
            count: 200,
            most: 200,
            unit: "people",
            credits_each: 1,
            estimated_credits: 200,
            balance: 50,
            left_out: 0,
            warnings: [],
            outcome: null,
          },
        },
      },
    ]);
    const spend = cardNamed("Get emails for 200 people");

    expect(within(spend).getByRole("button", { name: /Spend credits/ })).toBeDisabled();
    expect(spend).toHaveTextContent("More than the 50 credits you have left.");
  });

  it("a spoken yes on a Link purchase points to Link", async () => {
    await shown([
      {
        ...BASE,
        kind: "finance.buy",
        summary: "Buy a SaaStr pass",
        click_only: true,
        body: {
          kind: "finance.buy",
          purchase: {
            provider: "link",
            app: "Link",
            item: "SaaStr pass",
            merchant: "SaaStr",
            site: "saastr.com",
            amount: { amount_minor: 129900, currency: "USD", display: "$1,299.00" },
            lines: [],
            card: "Visa 4242",
            pay_with: [],
            status: "Waiting for you in Link",
            test: false,
            outcome: null,
            confirmation: null,
          },
        },
      },
    ]);

    act(() =>
      hear({ target: "card-1", verb: "approve", words: "buy it", at: Date.now() - UNDO_MS }),
    );

    expect(cardNamed("Buy a SaaStr pass")).toHaveTextContent("Allow it in Link");
    act(() => undoHeard("card-1"));
  });
});

describe("a website card", () => {
  it("shows each filled field cleanly as read-only metadata with no hidden editor", async () => {
    const { user } = await shown([
      {
        ...BASE,
        kind: "browser.send",
        summary: "InMail to Rosa",
        body: {
          kind: "browser.send",
          browser: {
            url: "https://www.linkedin.com/messaging",
            site: "LinkedIn",
            title: "Message Rosa",
            button: "Send",
            fields: [
              { label: "Subject", value: "Q4", one_line: true },
              { label: "Message", value: "Hi Rosa", one_line: false },
            ],
          },
        },
      },
    ]);
    const inmail = cardNamed("InMail to Rosa");
    expect(within(inmail).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(inmail).toHaveTextContent("Subject Q4");
    expect(inmail).toHaveTextContent("Message Hi Rosa");
    await user.click(within(inmail).getByText("Hi Rosa"));
    expect(within(inmail).queryByRole("textbox")).toBeNull();
  });
});

describe("a card's yes", () => {
  it("says what it does on its key, and its spoken yes goes at once", async () => {
    const { engine } = await shown([
      {
        ...BASE,
        summary: "Book Pilot review",
        yes_word: "Book",
        body: { kind: "calendar.change", calendar: { ...MEETING, action: "create" } },
      },
    ]);
    const meeting = cardNamed("Book Pilot review");

    expect(within(meeting).getByRole("button", { name: "Book" })).toBeEnabled();
    expect(within(meeting).queryByRole("button", { name: /Apply|Approve/ })).toBeNull();
    act(() => hear({ target: "card-1", verb: "approve", words: "book it", at: Date.now() }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "spoken" },
      ]),
    );
    expect(meeting).not.toHaveTextContent("Booking in");
  });
});

const write = (fields: Partial<ApprovalCard>): ApprovalCard => ({
  ...BASE,
  kind: "tool.action",
  account: "Northwind",
  click_only: true,
  ...fields,
});

describe("a tool's write", () => {
  it("a Linear comment says where it goes and what it says, under its own yes", async () => {
    await shown([
      write({
        summary: "Comment on a Linear issue",
        heading: "Comment on ENG-412",
        yes_word: "Comment",
        body: {
          kind: "tool.action",
          tool_action: {
            app: "Linear",
            lines: [
              { label: "Issue", value: "ENG-412" },
              { label: "Comment", value: "Customer wants Friday" },
            ],
          },
        },
      }),
    ]);
    const comment = cardNamed("Comment on a Linear issue");

    expect(comment).toHaveTextContent("Linear");
    expect(comment).toHaveTextContent("Issue ENG-412");
    expect(comment).toHaveTextContent("Comment Customer wants Friday");
    expect(within(comment).getByRole("button", { name: "Comment" })).toBeEnabled();
    expect(comment).not.toHaveTextContent("Show the exact request");
    expect(comment).not.toHaveTextContent("Action");
  });

  it("a routine change from a run someone else's message started is allowed once or denied", async () => {
    await shown([
      write({
        account: "Atlas",
        summary: "Change a routine",
        heading: "Delete the routine Kofi reply watch",
        yes_word: "Allow once",
        no_word: "Deny",
        body: {
          kind: "tool.action",
          tool_action: {
            app: "Routines",
            lines: [{ label: "Routine", value: "Kofi reply watch" }],
          },
        },
      }),
    ]);
    const change = cardNamed("Change a routine");

    expect(within(change).getByRole("button", { name: "Allow once" })).toBeEnabled();
    expect(within(change).getByRole("button", { name: "Deny" })).toBeEnabled();
    expect(within(change).queryByRole("button", { name: /Dismiss|Always/ })).toBeNull();
  });

  it("a Notion edit shows the words as they are and as they will be", async () => {
    await shown([
      write({
        summary: "Edit a Notion page",
        yes_word: "Update page",
        body: {
          kind: "tool.action",
          tool_action: {
            app: "Notion",
            lines: [
              { label: "Page", value: "Pilot plan" },
              { label: "Text", value: "Pilot starts in June", before: "Pilot starts in May" },
            ],
          },
        },
      }),
    ]);
    const edit = cardNamed("Edit a Notion page");

    expect(edit).toHaveTextContent("Text Pilot starts in May → Pilot starts in June");
    expect(within(edit).getByRole("button", { name: "Update page" })).toBeEnabled();
  });

  it("an apps-table change reads in the app's own words", async () => {
    await shown([
      write({
        summary: "Update record in Attio",
        yes_word: "Update record",
        body: {
          kind: "tool.action",
          tool_action: {
            app: "Attio",
            lines: [
              { label: "Record id", value: "rec_81" },
              { label: "Job title", value: "VP Sales" },
            ],
          },
        },
      }),
    ]);
    const change = cardNamed("Update record in Attio");

    expect(change).toHaveTextContent("Attio");
    expect(change).toHaveTextContent("Job title VP Sales");
    expect(within(change).getByRole("button", { name: "Update record" })).toBeEnabled();
  });
});
