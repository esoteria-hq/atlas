// Meeting stakes, on-demand briefs, Send join link, and closed-loop Write-up cards.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import type { Person } from "../../src/renderer/api/people";
import { FakeMeetings } from "./fake-meetings";
import { FakePeople } from "./fake-people";
import { openMainWindow, railTo, statuses } from "./open-main-window";
import {
  ACME,
  GLOBEX,
  NOW,
  acmeWith,
  at,
  calendar,
  heading,
  openFromSearch,
  panel,
  rolodex,
  sources,
  toAcme,
} from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("meeting stakes and closed-loop write-ups", () => {
  it("shows attendee deal stakes and relationship label on MeetingPeople, with dollar digits in Ink", async () => {
    const marcus: Person = {
      id: "p_marcus",
      email: "marcus@globex.com",
      name: "Marcus Lee",
      company: "Globex",
      title: "VP Sales",
      relationship: "client",
      profile: { openDeal: { amount: 40_000, currency: "USD" } },
    };
    const { user } = await openMainWindow({
      engine: rolodex(),
      sources: sources(calendar(), new FakePeople([marcus]).sources),
    });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    const guests = screen.getByRole("group", { name: "Guests" });
    expect(guests).toHaveTextContent("Globex, VP Sales · Client");
    const amount = within(guests).getByText("$40,000");
    expect(amount).toHaveClass("text-ink", "tabular-nums");
    expect(guests).toHaveTextContent("Grow");
  });

  it("offers Send join link on an upcoming meeting with a link and excludes Left out guests", async () => {
    const sent: [string, readonly string[]][] = [];
    const marcus: Person = {
      id: "p_marcus",
      email: "marcus@globex.com",
      name: "Marcus Lee",
      relationship: "client",
    };
    const leftOut: Person = {
      id: "p_dana",
      email: "dana@keel.com",
      name: "Dana Kim",
      relationship: "prospect",
      profile: { flags: { doNotContact: true } },
    };
    const call: CalendarMeeting = {
      ...GLOBEX,
      attendees: ["marcus@globex.com", "dana@keel.com"],
    };
    const { user } = await openMainWindow({
      sources: sources(new FakeMeetings([call, ACME]), {
        ...new FakePeople([marcus, leftOut]).sources,
        sendLink: async (meetingId: string, people: readonly string[]) => {
          sent.push([meetingId, people]);
        },
      }),
    });
    await openFromSearch(user, "Globex renewal call", "Meeting");
    await heading("Globex renewal call");
    const key = screen.getByRole("button", { name: "Send join link" });
    expect(key).toHaveAttribute("data-variant", "quiet");
    await user.click(key);
    await waitFor(() => expect(sent).toEqual([["globex", ["marcus@globex.com"]]]));
    expect(statuses()).toContain(
      "Atlas drafted the join link email. It waits in Needs you for your yes.",
    );
  });

  it("offers on-demand Write brief now on an upcoming meeting with no brief yet", async () => {
    const generated: string[] = [];
    const later: CalendarMeeting = {
      ...GLOBEX,
      id: "globex-next",
      title: "Globex follow-up",
      start: at(10, 10).toISOString(),
      end: at(10, 10, 30).toISOString(),
      brief: { state: "absent" },
    };
    const meetings = new FakeMeetings([GLOBEX, ACME, later]);
    const retryBrief = async (meetingId: string) => {
      generated.push(meetingId);
      const target = meetings.meetings.find((m) => m.id === meetingId);
      if (target) target.brief = { state: "drafting" };
    };
    const { user } = await openMainWindow({
      sources: sources(meetings, { retryBrief }),
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: /^Saturday, October 10/ }));
    const day = within(screen.getByRole("complementary", { name: "The day" }));
    await user.click(day.getByRole("button", { name: /Open the meeting/ }));
    await heading("Globex follow-up");
    const brief = panel("Brief");
    const writeNow = within(brief).getByRole("button", { name: "Write brief now" });
    expect(writeNow).toHaveAttribute("data-variant", "quiet");
    await user.click(writeNow);
    await waitFor(() => expect(generated).toEqual(["globex-next"]));
    expect(await within(brief).findByText(/Atlas is writing it/)).toBeVisible();
  });

  it("shows promise who and quote lines plus Ready from this call cards linking to Needs you", async () => {
    const engine = rolodex();
    const card: ApprovalCard = {
      id: "card-acme-followup",
      session_id: "rec-acme",
      kind: "email.send",
      account: "user@example.com",
      summary: "Email to priya@acme.com: Multi-year renewal pricing",
      row_title: "Multi-year renewal pricing to Priya Shah",
      row_detail: "Drafted after Acme check-in",
      status: "pending",
      lifecycle: { status: "pending" },
      edited: false,
      body: {
        kind: "email.send",
        email: {
          to: ["priya@acme.com"],
          cc: [],
          bcc: [],
          subject: "Multi-year renewal pricing",
          body: "Hi Priya, here are the three-year numbers.",
          thread_id: null,
        },
      },
      proposed_at: Math.floor(NOW.getTime() / 1000),
      click_only: false,
      yes_word: "Send",
      place: "approvals",
      category: "grow",
    };
    engine.cards.set(card.id, structuredClone(card));
    const meetings = acmeWith({
      yours: [
        {
          index: 0,
          who: "Priya Shah",
          task: "Send the multi-year price in writing",
          due: "Friday",
          doer: "atlas",
        },
      ],
      theirs: [
        {
          who: "Priya Shah",
          task: "Confirm the board date",
          quote: "I will confirm the board date by Tuesday.",
        },
      ],
    });
    const { user } = await openMainWindow({ engine, sources: sources(meetings) });
    await toAcme(user, "The write-up");
    const writeUp = panel("Write-up");
    expect(within(writeUp).getByText(/To Priya/)).toBeVisible();
    expect(within(writeUp).getByText("“I will confirm the board date by Tuesday.”")).toBeVisible();

    const ready = await within(writeUp).findByRole("region", { name: "Ready from this call" });
    expect(ready).toHaveTextContent("Send Multi-year renewal pricing to Priya Shah");
    expect(ready).toHaveTextContent("Drafted after Acme check-in");

    await user.click(within(ready).getByRole("button", { name: "Review in Needs you" }));
    expect(await heading("Needs you")).toBeVisible();
  });
});
