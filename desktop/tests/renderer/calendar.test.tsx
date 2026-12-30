// The Calendar: the month with the chosen day beside it, a meeting open to its documents, and the
// keyboard.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import type { Person } from "../../src/renderer/api/people";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { FakePeople } from "./fake-people";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo, statuses } from "./open-main-window";

/**
 * The innermost element whose whole text matches: the line's names and times are separate text
 * nodes.
 */
const whole = (want: string | RegExp) => (_: string, element: Element | null) => {
  const says = (node: Element) =>
    typeof want === "string" ? node.textContent === want : want.test(node.textContent ?? "");
  return !!element && says(element) && ![...element.children].some(says);
};

const NOW = new Date(2026, 9, 9, 9, 30);
const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 9, day, hour, minute).toISOString();

const STANDUP: CalendarMeeting = {
  id: "standup",
  title: "Team standup",
  start: at(9, 8, 30),
  end: at(9, 9),
  attendees: ["Sam Okafor"],
  flags: { internal: true },
  brief: { state: "absent" },
};
const GLOBEX: CalendarMeeting = {
  id: "globex",
  title: "Globex renewal call",
  start: at(9, 14, 30),
  end: at(9, 15),
  attendees: ["Marcus Lee"],
  joinUrl: "https://meet.example/globex",
  brief: { state: "ready", documentId: "pre-globex" },
};
const KEEL: CalendarMeeting = {
  id: "keel",
  title: "Keel Marine: trial review",
  start: at(6, 11),
  end: at(6, 11, 30),
  attendees: ["Dana Kim"],
  brief: { state: "ready", documentId: "pre-keel" },
  recording: {
    writeUp: { state: "ready", documentId: "post-keel" },
    transcript: { state: "ready" },
  },
};
const OFFSITE: CalendarMeeting = {
  id: "offsite",
  title: "Sales offsite",
  start: at(14, 0),
  end: at(16, 0),
  allDay: { from: "2026-10-14", to: "2026-10-16" },
  attendees: [],
  flags: { internal: true },
  brief: { state: "absent" },
};

const day = () => screen.getByRole("complementary", { name: "The day" });

async function openCalendar(meetings = new FakeMeetings([STANDUP, GLOBEX, KEEL, OFFSITE])) {
  const documents = new FakeDocuments(
    [
      { id: "pre-globex", kind: "pre", title: "Globex renewal call", hoursAgo: 2 },
      { id: "post-keel", kind: "post", title: "Keel Marine: trial review", hoursAgo: 70 },
    ],
    NOW,
  );
  const page = await openMainWindow({ sources: { ...documents.sources, ...meetings.sources } });
  await railTo(page.user, "Calendar");
  await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the Calendar", () => {
  it("opens on this month with today chosen, no redundant top orb line, and today's next call open beside it", async () => {
    await openCalendar();
    const glance = await screen.findByRole("list", { name: "At a glance" });
    expect(
      within(glance)
        .getAllByRole("listitem")
        .map((stat) => stat.textContent),
    ).toEqual(["2 today"]);
    expect(
      screen.queryByText(whole("Globex renewal call at 2:30 pm today. The brief is ready.")),
    ).toBeNull();
    expect(day()).toHaveTextContent("9FridayOct 2026");
    expect(day().querySelector(".chosen-head")).not.toHaveTextContent("Today");
    const rows = within(day()).getAllByRole("button", { expanded: true });
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("2:30 pm30 minMLGlobex renewal call");
    expect(within(day()).getByRole("button", { name: /The brief/ })).toHaveTextContent(
      "The briefReady",
    );
    expect(within(day()).queryByRole("button", { name: /The write-up/ })).not.toBeInTheDocument();
    expect(document.title).toBe("October 2026 · Calendar · Atlas");
  });

  it("offers What should I push for? in the bottom Say row; the brief opens from its day", async () => {
    const { user } = await openCalendar();
    const say = await screen.findByRole("group", { name: "Things to say" });
    expect(within(say).getByRole("button", { name: "“What should I push for?”" })).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Ask about your calendar" })).toBeInTheDocument();
    expect(document.querySelector("[data-ask-cue]")).toBeNull();
    expect(document.querySelector("main")?.textContent).not.toContain("When's my next meeting?");
    await user.click(within(day()).getByRole("button", { name: /The brief/ }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Globex renewal call" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Brief" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Brief" })).toBeInTheDocument();
  });

  it("Join opens the call's link in the browser and then says the rep is in the call", async () => {
    const { user } = await openCalendar();
    const opened = vi.spyOn(window.atlas.links, "open");
    await user.click(await within(day()).findByRole("button", { name: "Join" }));

    expect(opened).toHaveBeenCalledWith("https://meet.example/globex");
    expect(within(day()).getByText("In the call")).toBeInTheDocument();
    expect(within(day()).getByRole("button", { name: /Open the meeting/ })).toBeEnabled();
  });

  it("a day picked shows its meetings; a written-up one opens the meeting, its write-up on the page", async () => {
    const { user } = await openCalendar();
    await user.click(screen.getByRole("button", { name: "Tuesday, October 6, 1 meeting" }));

    expect(day()).toHaveTextContent("6TuesdayOct 20263 days ago");
    expect(within(day()).getByRole("button", { name: /The write-up/ })).toBeEnabled();
    expect(within(day()).getByRole("button", { name: /The transcript/ })).toBeEnabled();
    await user.click(within(day()).getByRole("button", { name: /The write-up/ }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Keel Marine: trial review" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Write-up" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Write-up" })).toBeInTheDocument();
  });

  it("names a picked day's guests at once, from the month's one people read", async () => {
    const asked: string[][] = [];
    const people = async (named: readonly string[]) => {
      asked.push([...named]);
      return {
        people: named.includes("dana@keel.example")
          ? [{ id: "dana", email: "dana@keel.example", name: "Dana Kim", relationship: null }]
          : [],
        reading: null,
      };
    };
    const keel = { ...KEEL, attendees: ["dana@keel.example"] };
    const documents = new FakeDocuments([], NOW);
    const meetings = new FakeMeetings([STANDUP, GLOBEX, keel, OFFSITE]);
    const { user } = await openMainWindow({
      sources: { ...documents.sources, ...meetings.sources, people },
    });
    await railTo(user, "Calendar");
    await waitFor(() => expect(asked.flat()).toContain("dana@keel.example"));
    const reads = asked.length;

    await user.click(screen.getByRole("button", { name: "Tuesday, October 6, 1 meeting" }));

    expect(within(day()).getByText("DK")).toBeInTheDocument();
    expect(asked).toHaveLength(reads);
  });

  it("goes to later months and back to today, saying the month it moves to", async () => {
    const { user } = await openCalendar();
    await user.click(screen.getByRole("button", { name: "Later month" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Calendar, November 2026" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Nothing on your calendar in November yet."),
    ).toBeInTheDocument();
    expect(statuses()).toContain("November 2026.");

    const [fromKeys, fromLine] = screen.getAllByRole("button", { name: "Back to today" });
    await user.click(fromLine as HTMLElement);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Earlier month" }));
    await user.click(fromKeys as HTMLElement);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" }),
    ).toBeInTheDocument();
  });

  it("announces the initial month when returning to it after navigating away", async () => {
    const { user } = await openCalendar();
    expect(statuses()).not.toContain("October 2026.");

    await user.click(screen.getByRole("button", { name: "Later month" }));
    await screen.findByRole("heading", { level: 1, name: "Calendar, November 2026" });
    expect(statuses()).toContain("November 2026.");

    await user.click(screen.getByRole("button", { name: "Earlier month" }));
    await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" });
    expect(statuses()).toContain("October 2026.");

    await user.click(screen.getByRole("button", { name: "Later month" }));
    await screen.findByRole("heading", { level: 1, name: "Calendar, November 2026" });
    const [, fromLine] = screen.getAllByRole("button", { name: "Back to today" });
    await user.click(fromLine as HTMLElement);
    await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" });
    expect(statuses()).toContain("October 2026.");
  });

  it("under the chosen day, says what comes next, and a press opens it on its day", async () => {
    const ahead: CalendarMeeting = { ...GLOBEX, id: "later", start: at(12, 10), end: at(12, 11) };
    const { user } = await openCalendar(new FakeMeetings([KEEL, GLOBEX, ahead]));
    const coming = await screen.findByRole("region", { name: "Coming up" });
    const rows = within(coming).getAllByRole("button");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("Mon Oct 1210 amGlobex renewal call");
    await user.click(rows[0] as HTMLElement);
    expect(day()).toHaveTextContent("12MondayOct 2026In 3 days");
    expect(within(day()).getByRole("button", { expanded: true })).toHaveTextContent("10 am1 hr");
    expect(screen.queryByRole("region", { name: "Coming up" })).toBeNull();
  });

  it("arrows on the month move the chosen day", async () => {
    const { user } = await openCalendar();
    screen.getByRole("button", { name: /Friday, October 9, today/ }).focus();
    await user.keyboard("{ArrowRight}");
    expect(day()).toHaveTextContent("10SaturdayOct 2026Tomorrow");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Saturday, October 10/ })).toHaveFocus(),
    );
    await user.keyboard("{ArrowDown}");
    expect(day()).toHaveTextContent("17SaturdayOct 2026In 8 days");
  });

  it("the page keys on a day chosen by pointer move a month and show where focus went", async () => {
    const { user } = await openCalendar();
    const led = () => document.documentElement.hasAttribute("data-keyboard");
    const heard: [string, boolean][] = [];
    const hear = (event: FocusEvent) => {
      const key = event.target instanceof HTMLElement ? event.target : null;
      if (key?.classList.contains("day-key"))
        heard.push([key.getAttribute("aria-label") ?? "", led()]);
    };
    document.addEventListener("focusin", hear, true);

    await user.click(screen.getByRole("button", { name: /^Saturday, October 31/ }));
    expect(led()).toBe(false);
    heard.length = 0;
    await user.keyboard("{PageDown}");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Monday, November 30/ })).toHaveFocus(),
    );
    expect(heard).toEqual([[expect.stringMatching(/^Monday, November 30/), true]]);
    await user.pointer({ keys: "[MouseLeft]", target: day() });
    expect(led()).toBe(false);

    await user.click(screen.getByRole("button", { name: "Later month" }));
    await user.click(await screen.findByRole("button", { name: /^Thursday, December 31/ }));
    expect(led()).toBe(false);
    heard.length = 0;
    await user.keyboard("{PageUp}");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Monday, November 30/ })).toHaveFocus(),
    );
    expect(heard).toEqual([[expect.stringMatching(/^Monday, November 30/), true]]);
    await user.pointer({ keys: "[MouseLeft]", target: day() });
    expect(led()).toBe(false);
    document.removeEventListener("focusin", hear, true);
  });

  it("Escape on a day chosen by pointer keeps focus there and leaves the window pointer-led", async () => {
    const { user } = await openCalendar();
    const key = screen.getByRole("button", { name: /Friday, October 9, today/ });
    await user.click(key);
    expect(key).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(key).toHaveFocus();
    expect(document.documentElement.hasAttribute("data-keyboard")).toBe(false);
  });

  it("an all-day event is on every day it covers", async () => {
    const { user } = await openCalendar();
    expect(
      screen.getByRole("button", { name: "Wednesday, October 14, no meetings, 1 all day" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Thursday, October 15, no meetings, 1 all day" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Thursday, October 15/ }));
    expect(day()).toHaveTextContent("All daySales offsite");
  });

  it("another month says what it holds, read apart from this month that the line speaks of", async () => {
    const meetings = new FakeMeetings([
      GLOBEX,
      { ...KEEL, id: "nov", title: "", start: at(41, 10), end: at(41, 10, 30) },
    ]);
    const { user } = await openCalendar(meetings);
    await user.click(screen.getByRole("button", { name: "Later month" }));

    expect(await screen.findByText(whole("Dana Kim, on Tue Nov 10 at 10 am."))).toBeInTheDocument();
    const read = (from: Date) => meetings.reads.some(([start]) => start === from.getTime());
    expect(read(new Date(2026, 9, 1))).toBe(true);
    expect(read(new Date(2026, 10, 1))).toBe(true);
  });

  it("a month it couldn't read draws no day as free, and Try again reads it again", async () => {
    const meetings = new FakeMeetings([GLOBEX]);
    meetings.failing = true;
    const { user } = await openCalendar(meetings);
    expect(
      await screen.findByText(whole("Atlas couldn't read your calendar. Nothing was changed.")),
    ).toBeInTheDocument();
    expect(screen.queryAllByRole("button", { name: /nothing scheduled/ })).toHaveLength(0);
    expect(within(day()).getByText("Atlas can't reach your calendar")).toBeInTheDocument();
    meetings.failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("button", { name: "Tuesday, October 13, nothing scheduled" }),
    ).toBeInTheDocument();
  });

  it("a month still being read keeps its skeleton, and no day's words", async () => {
    const meetings = new FakeMeetings([GLOBEX]);
    const release = meetings.hold();
    await openCalendar(meetings);
    expect(screen.queryAllByRole("button", { name: /nothing scheduled/ })).toHaveLength(0);
    expect(document.querySelectorAll(".month-days .day i").length).toBeGreaterThan(0);
    release();
    expect(
      await screen.findByRole("button", { name: "Friday, October 9, today, 1 meeting" }),
    ).toBeInTheDocument();
  });

  it("where this Atlas reads no calendar, says so", async () => {
    const meetings = new FakeMeetings([]);
    meetings.unreadable = true;
    await openCalendar(meetings);
    expect(await screen.findByText("This Atlas can't read a calendar yet.")).toBeInTheDocument();
  });

  it("with no calendar connected, dims the month under one line and one Connect key", async () => {
    const meetings = new FakeMeetings([]);
    meetings.calendar = "off";
    const { user } = await openCalendar(meetings);
    expect(
      await screen.findByText("Connect a calendar and Atlas sees your day."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/can't see your meetings/)).not.toBeInTheDocument();
    expect(screen.queryByText("Atlas can't see your day yet")).not.toBeInTheDocument();
    expect(screen.queryByText("Nothing scheduled")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New meeting" })).not.toBeInTheDocument();
    const month = document.querySelector(".cal-grid .month");
    expect(month?.closest("[inert]")).not.toBeNull();
    expect(screen.queryByText(/^0$/)).toBeNull();
    expect(screen.queryByText("today")).toBeNull();
    expect(month?.closest(".no-calendar")).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Connectors" })).toBeVisible();
  });

  it("prints only stats above zero, and none when all are zero", async () => {
    const ahead: CalendarMeeting = { ...GLOBEX, id: "later", start: at(12, 10), end: at(12, 11) };
    await openCalendar(new FakeMeetings([ahead]));
    await screen.findByRole("heading", { level: 1, name: "Calendar, October 2026" });
    await screen.findByRole("textbox", { name: "Ask about your calendar" });
    expect(screen.queryByRole("list", { name: "At a glance" })).toBeNull();
    expect(document.querySelector("main")?.textContent).not.toContain("0 today");
  });

  it("with nothing left today, offers the next brief's prompt in the bottom Say row with no redundant top line", async () => {
    const ahead: CalendarMeeting = { ...GLOBEX, id: "later", start: at(12, 10), end: at(12, 11) };
    await openCalendar(new FakeMeetings([STANDUP, ahead]));
    const say = await screen.findByRole("group", { name: "Things to say" });
    expect(within(say).getByRole("button", { name: "“What should I push for?”" })).toBeVisible();
    expect(screen.queryByText("Nothing else on today.")).toBeNull();
    expect(document.querySelector("[data-ask-cue]")).toBeNull();
    expect(document.querySelectorAll('main [data-variant="primary"]')).toHaveLength(0);
  });

  it("with nothing ahead in the month, shows no stats and no redundant top orb line", async () => {
    await openCalendar(new FakeMeetings([KEEL]));
    await screen.findByRole("textbox", { name: "Ask about your calendar" });
    expect(screen.queryByText("Nothing else on today.")).toBeNull();
    expect(screen.queryByRole("list", { name: "At a glance" })).toBeNull();
  });

  it("with a calendar connected and nothing on the day, says Nothing scheduled and puts the prompt in the bottom Say row", async () => {
    await openCalendar(new FakeMeetings([]));
    const empty = await within(day()).findByText("Nothing scheduled");
    expect(empty.tagName).toBe("P");
    expect(empty).toHaveClass("text-row", "text-ink-3");
    expect(day().querySelector(".meetings")).toBeNull();
    expect(screen.queryByText("Atlas can't see your day yet")).not.toBeInTheDocument();
    const say = await screen.findByRole("group", { name: "Things to say" });
    expect(within(say).getByRole("button", { name: "“When's my next meeting?”" })).toBeVisible();
    expect(document.querySelector("[data-ask-cue]")).toBeNull();
  });

  it("today's meetings are found in ⌘K and open their page", async () => {
    const { user } = await openMainWindow({
      sources: new FakeMeetings([STANDUP, GLOBEX, KEEL]).sources,
    });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "standup");
    const row = await within(screen.getByRole("listbox", { name: "Results" })).findByRole(
      "option",
      {
        name: /Team standup/,
      },
    );
    expect(row).toHaveTextContent("Team standup");
    expect(row).toHaveTextContent("Today");
    await user.click(row);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Team standup" }),
    ).toBeInTheDocument();
  });

  it("Documents' Everything list offers Open Calendar", async () => {
    const { user } = await openMainWindow({
      sources: new FakeDocuments([{ id: "x", kind: "morning", title: "Your Friday brief" }], NOW)
        .sources,
    });
    await railTo(user, "Home");
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "documents{Enter}");
    await user.click(await screen.findByRole("button", { name: "How long documents stay" }));
    await user.click(await screen.findByRole("button", { name: "Open Calendar" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: /Calendar, October 2026/ }),
    ).toBeInTheDocument();
  });

  it("for a 1 to 6 guest call in the day rail, shows guest names, role, Grow deal stakes, Left out note, and opens People", async () => {
    const marcus: Person = {
      id: "p_marcus",
      email: "marcus@globex.com",
      name: "Marcus Lee",
      company: "Globex",
      title: "VP Sales",
      relationship: "client",
      profile: { openDeal: { amount: 40_000, currency: "USD" } },
    };
    const dana: Person = {
      id: "p_dana",
      email: "dana@keel.com",
      name: "Dana Kim",
      company: "Keel",
      relationship: "prospect",
      profile: { flags: { doNotContact: true } },
    };
    const engine = new FakeEngine();
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "people/marcus-lee.md",
          name: "Marcus Lee",
          company_name: "Globex",
          title: "VP Sales",
          relationship: "client",
          tab: "clients",
          emails: ["marcus@globex.com"],
        }),
        { handles: ["marcus@globex.com"] },
      ),
    );
    const call: CalendarMeeting = {
      ...GLOBEX,
      attendees: ["marcus@globex.com", "dana@keel.com"],
    };
    const { user } = await openMainWindow({
      engine,
      sources: {
        ...new FakePeople([marcus, dana]).sources,
        ...new FakeMeetings([call]).sources,
      },
    });
    await railTo(user, "Calendar");
    const guests = await within(day()).findByRole("list", { name: "Guests" });
    expect(guests).toHaveTextContent("Marcus Lee");
    expect(guests).toHaveTextContent("Globex, VP Sales");
    const figure = within(guests).getByText("$40,000");
    expect(figure).toHaveClass("text-ink");
    expect(guests).toHaveTextContent("Grow");
    expect(guests).toHaveTextContent("Dana Kim");
    expect(guests).toHaveTextContent("Left out");

    await user.click(within(guests).getByRole("button", { name: /Marcus Lee/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Marcus Lee" })).toBeVisible();
  });
});
