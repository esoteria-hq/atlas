// A meeting's page that opens at once (ESO-484): what was asked on it, its people and the page
// itself come from what the window already read or the page copy kept, before Atlas answers.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeMeetings } from "./fake-meetings";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, railTo, settle } from "./open-main-window";
import {
  ACME,
  calendar,
  chat,
  GLOBEX,
  keptAsks,
  NOW,
  openAcme,
  RECORD,
  rolodex,
  sources,
  toAcme,
} from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a meeting's page that opens at once", () => {
  // ESO-484: a page's asks were read again on every visit, the page saying "Opening what you asked
  // here before…" for 0.3 s first (Arjun Kapoor's page, run 2026-11-25-14-22-47-35).
  it("what was asked here before opens at once on the next visit, before Atlas answers", async () => {
    const asks = keptAsks();
    let answering = true;
    const keptConversation = (key: string) =>
      answering
        ? (asks.sources.keptConversation?.(key) ?? Promise.resolve([]))
        : new Promise<never>(() => undefined);
    const { user } = await openAcme(calendar(), { ...asks.sources, keptConversation });
    await user.type(
      screen.getByRole("textbox", { name: "Ask about this call" }),
      "Who is Priya?{Enter}",
    );
    const answers = () => within(chat()).getByRole("region", { name: "Answers on this page" });
    await waitFor(() => expect(answers()).toHaveTextContent("Priya leads procurement."));

    answering = false;
    await railTo(user, "Home");
    await toAcme(user);

    expect(within(chat()).getByText("Who is Priya?")).toBeInTheDocument();
    expect(screen.queryByText("Opening this meeting's chat…")).toBeNull();
  });

  it("draws no line while it opens what was asked here before for the first time", async () => {
    const asks = keptAsks();
    const keptConversation = () => new Promise<never>(() => undefined);
    await openAcme(calendar(), { ...asks.sources, keptConversation });

    expect(screen.queryByText("Opening this meeting's chat…")).toBeNull();
  });

  // ESO-484 (live): an ask whose task failed was drawn from the page copy at the next launch and
  // gone at the one after, as Atlas keeps no record of it; the page now keeps what Atlas kept.
  it("an ask Atlas kept no record of isn't kept for the next visit", async () => {
    const asks = keptAsks();
    const askAboutPage = async () => ({ text: "Task failed: the model stopped.", looked: [] });
    const { user } = await openAcme(calendar(), { ...asks.sources, askAboutPage });
    await user.type(
      screen.getByRole("textbox", { name: "Ask about this call" }),
      "Who is Priya?{Enter}",
    );
    await within(chat()).findAllByText(/Task failed/);
    await settle();

    await railTo(user, "Home");
    await toAcme(user);

    expect(within(chat()).queryByText("Who is Priya?")).toBeNull();
  });

  // ESO-484: a meeting's page read its people under a key of its own that nothing read ahead, so
  // they came after the page; the Calendar's month read named them already.
  it("names its people at once from the Calendar's month read", async () => {
    let asked = 0;
    const people = async (named: readonly string[]) => {
      asked += 1;
      if (asked > 1) return new Promise<never>(() => undefined);
      return {
        people: named.includes("dana@keel.example")
          ? [{ id: "dana", email: "dana@keel.example", name: "Dana Kim", relationship: null }]
          : [],
        reading: null,
      };
    };
    const meetings = new FakeMeetings([GLOBEX, { ...ACME, attendees: ["dana@keel.example"] }]);
    meetings.pages.set("acme", { record: RECORD });
    const { user } = await openMainWindow({ sources: sources(meetings, { people }) });
    await railTo(user, "Calendar");
    await waitFor(() => expect(asked).toBe(1));

    await toAcme(user);

    expect(
      within(screen.getByRole("group", { name: "Guests" })).getByText(/Dana Kim/),
    ).toBeInTheDocument();
  });

  // ESO-484 (run 2026-11-26-06-52-09-35): after a relaunch a meeting's page said "Reading your
  // calendar." for one round trip: its read was the one the page copy didn't keep.
  it("opens at once at the next launch with what it last showed, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: rolodex(), sources: sources(), pageCopy: shelf });
    await toAcme(first.user);
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey.join(" "))).toContain(
        "meeting acme",
      ),
    );
    cleanup();

    const silent = { meeting: () => new Promise<never>(() => undefined) };
    const next = await openMainWindow({
      engine: rolodex(),
      sources: sources(calendar(), silent),
      pageCopy: shelf,
    });
    await toAcme(next.user);

    expect(screen.queryByText("Reading your calendar.")).toBeNull();
  });
});
