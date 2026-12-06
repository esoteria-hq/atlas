// A meeting with many guests (issue 54): past six, its guests are one line, a few faces, the names
// Atlas knows, "and N others" and the count, never the user, with See all opening everyone in a
// side panel, grouped and searchable; on the meeting's page, in the Calendar and on an invite's
// card. A small meeting still shows each guest.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { Meeting } from "../../src/renderer/api/meetings";
import type { Person } from "../../src/renderer/api/people";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { FakePeople } from "./fake-people";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

/** Friday Oct 9 2026, 9:30 am. */
const NOW = new Date(2026, 9, 9, 9, 30);
const at = (hour: number, minute = 0) => new Date(2026, 9, 9, hour, minute);

const PRIYA: Person = {
  id: "p_priya",
  email: "priya@acme.com",
  name: "Priya Shah",
  company: "Acme",
  relationship: "client",
};
const MARCUS: Person = {
  id: "p_marcus",
  email: "marcus@globex.com",
  name: "Marcus Lee",
  company: "Globex",
  relationship: "client",
};
/** The user, as `rep.get` knows them. */
const JORDAN = { name: "Jordan Avery", addresses: ["jordan@keel.com"] };
const STRANGERS = Array.from({ length: 10 }, (_, i) => `guest${i + 1}@example.org`);

/** A town hall: the user, ten guests Atlas knows only by address, and Marcus and Priya, organized
 * by Marcus. */
const TOWN_HALL: Meeting = {
  id: "town-hall",
  title: "Partner town hall",
  start: at(14, 30).toISOString(),
  end: at(15, 30).toISOString(),
  attendees: [
    "jordan@keel.com",
    ...STRANGERS.slice(0, 5),
    "marcus@globex.com",
    "priya@acme.com",
    ...STRANGERS.slice(5),
  ],
  organizer: "marcus@globex.com",
  brief: { state: "absent" },
};
const SMALL: Meeting = {
  ...TOWN_HALL,
  id: "pricing",
  title: "Pricing call",
  start: at(16).toISOString(),
  end: at(16, 30).toISOString(),
  attendees: ["jordan@keel.com", "priya@acme.com", "guest1@example.org"],
};

/** The engine's Rolodex with Priya and Marcus, whose pages open by their address. */
function rolodex() {
  const engine = new FakeEngine();
  for (const [person, slug] of [
    [PRIYA, "priya-shah"],
    [MARCUS, "marcus-lee"],
  ] as const) {
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: `people/${slug}.md`,
          name: person.name ?? "",
          company_name: person.company ?? null,
          relationship: "client",
          tab: "clients",
          emails: [person.email],
        }),
        { handles: [person.email] },
      ),
    );
  }
  return engine;
}

const sources = (meetings: Meeting[]) => ({
  ...new FakePeople([PRIYA, MARCUS]).sources,
  ...new FakeMeetings(meetings).sources,
  rep: async () => JORDAN,
});

/** Opens a meeting's page from the Calendar's day, as the user would. */
async function openMeeting(meeting: Meeting) {
  const page = await openMainWindow({ engine: rolodex(), sources: sources([TOWN_HALL, SMALL]) });
  await railTo(page.user, "Calendar");
  const day = await screen.findByRole("complementary", { name: "The day" });
  const row = within(day).getByRole("button", { name: new RegExp(meeting.title) });
  if (row.getAttribute("aria-expanded") !== "true") await page.user.click(row);
  await page.user.click(within(day).getByRole("button", { name: /Open the meeting/ }));
  await screen.findByRole("heading", { level: 1, name: meeting.title });
  return page;
}

const guests = () => screen.getByRole("group", { name: "Guests" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a meeting with many guests", () => {
  it("shows three rows, the people Atlas knows first, never the user, and the rest under one fold (R98)", async () => {
    await openMeeting(TOWN_HALL);
    const rows = await waitFor(() => {
      const found = within(guests()).getAllByRole("listitem");
      expect(found).toHaveLength(4);
      return found;
    });
    expect(rows[0]).toHaveTextContent("Marcus Lee");
    expect(rows[1]).toHaveTextContent("Priya Shah");
    expect(guests()).not.toHaveTextContent(/jordan|\(you\)/i);
    const fold = within(guests()).getByRole("button", { name: "See all 12 people invited" });
    expect(fold).toHaveTextContent("9 more");
    expect(fold.closest("li")).toHaveAttribute("data-fold-row");
  });

  it("See all lists everyone, the people Atlas knows first, and finds someone", async () => {
    const { user } = await openMeeting(TOWN_HALL);
    const seeAll = await within(guests()).findByRole("button", {
      name: "See all 12 people invited",
    });
    await user.click(seeAll);

    const panel = await screen.findByRole("dialog", { name: "12 people invited" });
    const known = within(panel).getByRole("list", { name: "People you know (2)" });
    const others = within(panel).getByRole("list", { name: "Others (10)" });
    expect(
      within(known)
        .getAllByRole("listitem")
        .map((row) => row.textContent),
    ).toEqual(["MLMarcus LeeGlobex", "PSPriya ShahAcme"]);
    expect(within(others).getAllByRole("listitem")[0]).toHaveTextContent("guest1example.org");
    expect(panel).not.toHaveTextContent(/jordan/i);
    const groups = within(panel).getAllByRole("heading", { level: 3 });
    expect(groups.map((group) => group.textContent)).toEqual([
      "People you know (2)",
      "Others (10)",
    ]);

    await user.type(within(panel).getByRole("searchbox", { name: "Find someone" }), "guest10");
    expect(within(panel).queryByRole("list", { name: /People you know/ })).not.toBeInTheDocument();
    const found = within(panel).getByRole("list", { name: "Others (1)" });
    expect(within(found).getByRole("listitem")).toHaveTextContent("guest10example.org");

    await user.clear(within(panel).getByRole("searchbox", { name: "Find someone" }));
    await user.type(within(panel).getByRole("searchbox", { name: "Find someone" }), "nobody");
    expect(panel).toHaveTextContent("No one invited matches “nobody”.");

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(seeAll).toHaveFocus());
  });

  it("someone in the list the Rolodex has opens their page", async () => {
    const { user } = await openMeeting(TOWN_HALL);
    await user.click(
      await within(guests()).findByRole("button", { name: "See all 12 people invited" }),
    );
    const panel = await screen.findByRole("dialog", { name: "12 people invited" });
    await user.click(within(panel).getByRole("button", { name: /Priya Shah/ }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Priya Shah" }),
    ).toBeInTheDocument();
  });

  it("a small meeting still shows each guest, and no See all", async () => {
    await openMeeting(SMALL);
    const faces = await waitFor(() => {
      const found = guests();
      expect(found).toHaveTextContent("Priya Shah");
      return found;
    });
    expect(within(faces).getByRole("button", { name: /Priya Shah/ })).toBeInTheDocument();
    // Someone with no Rolodex page prints the address whole, as given (RULINGS-R5-VERDICT D5).
    expect(faces).toHaveTextContent("guest1@example.org");
    expect(within(faces).queryByRole("button", { name: "See all" })).not.toBeInTheDocument();
  });

  it("in the Calendar, the open meeting gives the same line, and its faces leave the user out", async () => {
    const { user } = await openMainWindow({
      engine: rolodex(),
      sources: sources([TOWN_HALL, SMALL]),
    });
    await railTo(user, "Calendar");
    const day = await screen.findByRole("complementary", { name: "The day" });
    const row = await within(day).findByRole("button", { name: /Partner town hall/ });
    await waitFor(() => expect(row).toHaveTextContent("2:30MLPSGPartner town hall"));
    expect(row).toHaveAttribute("aria-expanded", "true");
    const line = within(day).getByRole("group", { name: "Guests" });
    expect(line).toHaveTextContent("Marcus Lee, Priya Shah and 10 others");
    await user.click(within(line).getByRole("button", { name: "See all" }));
    expect(await screen.findByRole("dialog", { name: "12 people invited" })).toBeInTheDocument();
  });
});

describe("an invite's card with many guests", () => {
  const INVITE = {
    action: "create" as const,
    title: "Partner town hall",
    start: "2026-10-16T21:00:00Z",
    end: "2026-10-16T22:00:00Z",
    attendees: TOWN_HALL.attendees,
    location: "",
    description: "",
    response: null,
  };
  const CARD: ApprovalCard = {
    id: "card-1",
    session_id: "session-1",
    kind: "calendar.change",
    account: "jordan@keel.com",
    summary: "Invite the partners",
    status: "pending",
    edited: false,
    problem: null,
    link: null,
    email: null,
    calendar: INVITE,
    request: null,
    slack: null,
    crm: null,
    note: null,
    text_message: null,
    spend: null,
    app_action: null,
    app_launch: null,
    campaign: null,
    browser: null,
    finance: null,
    purchase: null,
    proposed_at: 1_791_558_000,
    click_only: false,
    yes_word: "Send",
    place: "approvals",
    category: "answer",
  };

  async function shown(card: ApprovalCard) {
    const engine = rolodex();
    engine.cards.set(card.id, structuredClone(card));
    const page = await openMainWindow({
      engine,
      sources: { ...new FakePeople([PRIYA, MARCUS]).sources, rep: async () => JORDAN },
    });
    await railTo(page.user, /^Needs you/);
    return { ...page, card: await screen.findByRole("region", { name: card.summary }) };
  }

  it("gives its guests as one line with See all", async () => {
    const { user, card } = await shown(CARD);
    const line = await waitFor(() => {
      const found = within(card).getByRole("group", { name: "Guests" });
      expect(found).toHaveTextContent("Marcus Lee, Priya Shah and 10 others");
      return found;
    });
    expect(line).toHaveTextContent("12 people");
    expect(card).not.toHaveTextContent("guest1@example.org");
    await user.click(within(line).getByRole("button", { name: "See all" }));
    expect(await screen.findByRole("dialog", { name: "12 people invited" })).toBeInTheDocument();
  });

  it("a small invite still lists each guest's address", async () => {
    const { card } = await shown({
      ...CARD,
      calendar: { ...INVITE, attendees: ["priya@acme.com", "guest1@example.org"] },
    });
    expect(card).toHaveTextContent("Guests priya@acme.com, guest1@example.org");
    expect(within(card).queryByRole("button", { name: "See all" })).not.toBeInTheDocument();
  });
});
