// An empty new chat invites the user in.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dayInvites, nextToCome, OR_TRY } from "../../src/renderer/app/session/new-chat-invite";
import { HEALTHY } from "../../src/shared/key-health";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { type MainWindowOptions, openMainWindow } from "./open-main-window";

describe("what a new chat offers from the user's day", () => {
  it("the next meeting first, then what stops Atlas, two at most", () => {
    expect(
      dayInvites({
        next: { title: "Acme intro call", time: "3:00 pm" },
        stops: [{ title: "Post in #deals" }, { title: "Email Marcus" }],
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
      stops: [{ title: "Post in #deals" }],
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
    const page = await openMainWindow({ engine, served });
    await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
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

  it("invites: the greeting, the key to say it, from your day and Or try", async () => {
    const { invite } = await openNewChat();
    expect(within(invite).getByRole("heading", { name: "What should we work on?" })).toBeVisible();
    expect(invite).toHaveTextContent("and say it");
    expect(screen.getAllByText("and say it")).toHaveLength(1);
    const day = within(invite).getByRole("list", { name: "From your day" });
    expect(
      within(day)
        .getAllByRole("button")
        .map((row) => row.textContent),
    ).toEqual([
      "Who has gone quiet this month?From your mail and the Rolodex",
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
          "Who has gone quiet this month?From your mail and the Rolodex",
        ]),
      );
    });

    it.each([
      ["empty", ""],
      ["spaces-only", "   "],
    ])("uses the displayed meeting time when the title is %s", async (_kind, title) => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(now);
      const engine = new FakeEngine();
      engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
      engine.calendar.meetings = [{ ...kestrel, title }];
      const { invite, user } = await openNewChat(engine, { meetings: "engine" });
      const tile = await within(invite).findByRole("button", {
        name: /Your next meeting, at 8:30 pm/,
      });
      const words = "Prep me for my 8:30 pm meeting today";
      expect(tile).toHaveTextContent(words);
      await user.click(tile);
      await waitFor(() =>
        expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(words),
      );
      expect(engine.requests.filter((request) => request.method === "prompt.submit")).toEqual([]);
    });

    it("with only one under way, no meeting row", () => {
      expect(nextToCome([workshop], now.getTime())).toBeNull();
      expect(nextToCome([workshop, kestrel], now.getTime())).toEqual({
        title: "Kestrel Labs discovery",
        time: "8:30 pm",
      });
    });
  });

  it("a press puts its words in the box, unsent", async () => {
    const { user, invite, engine } = await openNewChat();
    await user.click(within(invite).getByRole("button", { name: /^Who has gone quiet/ }));

    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await waitFor(() => expect(box).toHaveValue("Who has gone quiet this month?"));
    expect(engine.requests.filter((request) => request.method === "prompt.submit")).toEqual([]);

    await user.clear(box);
    await user.click(within(invite).getByRole("button", { name: "Research a company" }));
    await waitFor(() => expect(box).toHaveValue("Research "));
  });
});
