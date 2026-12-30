// An empty new chat invites the user in.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dayInvites, nextToCome, OR_TRY } from "../../src/renderer/app/session/new-chat-invite";
import { HEALTHY } from "../../src/shared/key-health";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { type MainWindowOptions, openMainWindow } from "./open-main-window";
import { openFromRail } from "./open-session";

describe("what a new chat offers from the user's day", () => {
  it("the next meeting first, then what stops Atlas, two at most", () => {
    expect(
      dayInvites({
        next: { title: "Acme intro call", time: "3:00 pm" },
        stops: [
          { title: "Post in #deals", icon: "chat" },
          { title: "Email Marcus", icon: "chat" },
        ],
      }).map((invite) => invite.words),
    ).toEqual(["Prep me for Acme intro call", "Help me with “Post in #deals”"]);
  });

  it("with nothing on the day, the two that read the user's mail and pipeline", () => {
    expect(dayInvites({ next: null, stops: [] }).map((invite) => invite.words)).toEqual([
      "Who has gone quiet this month?",
      "What moved in my pipeline this week?",
    ]);
  });

  it("says where each came from", () => {
    const [meeting, stop] = dayInvites({
      next: { title: "Acme intro call", time: "3:00 pm" },
      stops: [{ title: "Post in #deals", icon: "chat" }],
    });
    expect(meeting?.line).toBe("Your next meeting, at 3:00 pm");
    expect(stop?.line).toBe("Atlas is stopped on it");
  });

  it("offers four things Atlas can do", () => {
    expect(OR_TRY.map((one) => one.words)).toEqual([
      "Research a company",
      "Draft an email",
      "Find a time",
      "Build a list",
    ]);
  });
});

describe("an empty new chat", () => {
  async function openNewChat(engine = new FakeEngine(), served?: MainWindowOptions["served"]) {
    engine.stored.createdWith("teammate-empty", { chat_mode: "teammate" });
    engine.stored.session("teammate-empty").title = "Blank teammate chat";
    const page = await openMainWindow({ engine, ...(served !== undefined ? { served } : {}) });
    await openFromRail("Blank teammate chat");
    const invite = await screen.findByRole("region", { name: "What should we work on?" });
    return { ...page, engine, invite };
  }

  it("offers no key to say it while another app holds Talk to Atlas's key", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, taken: ["compose"] };
    const page = await openMainWindow({ platform: "linux", keys });
    await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const invite = await screen.findByRole("region", { name: "What should we work on?" });

    await waitFor(() => expect(invite).not.toHaveTextContent("and say it"));
    expect(screen.queryByText("Space")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toBeVisible();
  });

  it("invites: the greeting, from your day and Or try without a keyboard hint", async () => {
    const { invite } = await openNewChat();
    expect(within(invite).getByRole("heading", { name: "What should we work on?" })).toBeVisible();
    expect(invite).not.toHaveTextContent("and say it");
    const day = within(invite).getByRole("list", { name: "From your day" });
    expect(
      within(day)
        .getAllByRole("button")
        .map((row) => row.textContent),
    ).toEqual([
      "Who has gone quiet this month?From your mail and People",
      "What moved in my pipeline this week?Deals won, lost and slipping",
    ]);
    const tries = within(invite).getByRole("list", { name: "Or try" });
    expect(within(tries).getAllByRole("button")).toHaveLength(4);
    expect(screen.queryByText("Ask Atlas anything")).toBeNull();
  });

  describe("names the next meeting that has not started, never one under way", () => {
    afterEach(() => vi.useRealTimers());
    const now = new Date(2026, 10, 18, 19, 44);
    const at = (hour: number, minute = 0) => new Date(2026, 10, 18, hour, minute).toISOString();
    const workshop = {
      id: "workshop",
      title: "Q4 territory planning workshop",
      start: at(19, 15),
      end: at(21, 45),
      attendees: ["sofia@lumora.com"],
      transcript_state: "absent" as const,
      brief_state: "absent" as const,
      write_up_state: "absent" as const,
    };
    const kestrel = {
      id: "kestrel",
      title: "Kestrel Labs discovery",
      start: at(20, 30),
      end: at(21),
      attendees: ["elena@kestrellabs.com"],
      transcript_state: "absent" as const,
      brief_state: "absent" as const,
      write_up_state: "absent" as const,
    };

    it("with one under way and one to come, the one to come", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(now);
      const engine = new FakeEngine();
      engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
      engine.calendar.meetings = [workshop, kestrel];
      const { invite } = await openNewChat(engine, { meetings: "engine" });

      await waitFor(() =>
        expect(
          within(within(invite).getByRole("list", { name: "From your day" }))
            .getAllByRole("button")
            .map((row) => row.textContent),
        ).toEqual([
          "Prep me for Kestrel Labs discoveryYour next meeting, at 8:30 pm",
          "Who has gone quiet this month?From your mail and People",
        ]),
      );
    });

    it("offers it once in a chat of its own: no card for “my next meeting” beside it", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(now);
      const engine = new FakeEngine();
      engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
      engine.calendar.meetings = [kestrel];
      const page = await openMainWindow({ engine, served: { meetings: "engine" } });
      await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
      await waitFor(() =>
        expect(
          within(screen.getByRole("list", { name: "Or try" }))
            .getAllByRole("button")
            .map((card) => card.textContent),
        ).toEqual([
          "Prep me for Kestrel Labs discoveryYour next meeting, at 8:30 pm",
          "Catch up on emailSummarize what actually needs a reply today",
          "Research a companyBuild a crisp brief before outreach or a call",
        ]),
      );
    });

    it("with only one under way, no meeting row", () => {
      expect(nextToCome([workshop], now.getTime())).toBeNull();
      expect(nextToCome([workshop, kestrel], now.getTime())).toEqual({
        title: "Kestrel Labs discovery",
        time: "8:30 pm",
      });
    });
  });

  it("one with something left to say fills the box, and one that says it all is sent", async () => {
    const { user, invite, engine } = await openNewChat();
    const sent = () => engine.requests.filter((request) => request.method === "prompt.submit");
    await user.click(within(invite).getByRole("button", { name: "Research a company" }));
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await waitFor(() => expect(box).toHaveValue("Research "));
    expect(sent()).toEqual([]);

    await user.click(within(invite).getByRole("button", { name: /^Who has gone quiet/ }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(JSON.stringify(sent()[0]?.params)).toContain("Who has gone quiet this month?");
  });
});
