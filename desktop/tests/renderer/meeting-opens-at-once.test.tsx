// A meeting's page that opens at once.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeMeetings } from "./fake-meetings";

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
  sources,
  toAcme,
} from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("a meeting's page that opens at once", () => {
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
});
