// The browser preview's world (desktop/preview) over the main window, as the tests open it: every
// kind of card the engine proposes waits on Approvals, a routine's question leads them, and the
// chats hold a durable task, files and a question, so a design review in the preview sees them all.
import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { seedWorld } from "../../preview/world";
import type { Served } from "../../src/renderer/api/source-map";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import {
  openCard,
  openMainWindow,
  railTo,
  searchTo,
  shownCard,
  cardOf,
  actOf,
} from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

/** Every kind of card: the contract gaining one fails the typecheck here until it is listed. */
const KINDS: Record<ApprovalCard["kind"], true> = {
  "email.send": true,
  "calendar.change": true,
  "google.request": true,
  "microsoft.request": true,
  "slack.send": true,
  "crm.change": true,
  "notes.append": true,
  "imessage.send": true,
  "credits.spend": true,
  "instantly.send": true,
  "browser.send": true,
  "app.launch": true,
  "finance.write": true,
  "finance.buy": true,
  "tool.action": true,
  "sales.quote": true,
  "rule.change": true,
  "auto_review.action": true,
  "mac_app.use": true,
  "skill.save": true,
  "lessons.offer": true,
};

async function openWorld(served?: Served) {
  const engine = new FakeEngine();
  const computer = new FakeComputer();
  computer.allowAll();
  seedWorld(engine, computer);
  return openMainWindow({ engine, computer, served });
}

describe("the preview's world", () => {
  // The world is seeded hours before now, and Today's output shows only today's: mid-afternoon,
  // every seed meant for today is today's. Only the date is faked, so typing still works.
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 10, 15));
  });

  it("has a card of every kind waiting, a purchase paid each way, and shows each on Approvals", async () => {
    const { engine, user } = await openWorld();
    const waiting = [...engine.cards.values()].filter((card) => card.status === "pending");
    expect(new Set(waiting.map((card) => card.kind))).toEqual(new Set(Object.keys(KINDS)));
    expect(new Set(waiting.map((card) => card.purchase?.provider).filter(Boolean))).toEqual(
      new Set(["link", "ramp"]),
    );

    await railTo(user, /^Needs you/);
    for (const card of waiting) expect(await openCard(user, card.summary)).toBeInTheDocument();
    expect(await openCard(user, "Which region?")).toBeInTheDocument();
    // Twenty cards drawn whole take jsdom a while.
  }, 30_000);

  it("has a card carrying the rep's own figure", async () => {
    const { user } = await openWorld();
    await railTo(user, /^Needs you/);
    const text = await openCard(user, "Text to Acme deal");
    expect(text).toHaveTextContent("Grow: $15,000 Grow · You said");
  }, 30_000);

  it("has a chat with a long job, its files, and Atlas's question, but never its plan", async () => {
    await openWorld();

    await openFromRail("Q4 territory research");
    // The job's plan is Atlas's own working state, like its steps: never shown in the chat.
    expect(screen.queryByRole("region", { name: cardOf("Plan") })).toBeNull();
    // The file's own card, with Open preview: until the chat's file list arrives, the same name
    // shows on a waiting card that the real one then replaces, so a card found too early is gone
    // from the page by the time it is checked (CI 2026-11-07, three runs in a row).
    await waitFor(() =>
      expect(
        within(within(sessionLog()).getByRole("group", { name: "Q4 territory.xlsx" })).getByRole(
          "button",
          { name: "Open preview" },
        ),
      ).toBeInTheDocument(),
    );
    expect(await shownCard("Count Wingtip's contractors too?")).toBeInTheDocument();
  });

  it("has each kind of Atlas card from a routine and from Atlas's own work", async () => {
    const { user } = await openWorld();
    const about = async (name: string, from: string, onNeeds = false) => {
      if (onNeeds) {
        expect(within(await openCard(user, name)).getAllByText(from)[0]).toBeVisible();
        return;
      }
      // On Home a Finding's row says where it came from in its description; opened, its body
      // grows under it.
      await shownCard(name);
      expect(screen.getByRole("button", { name: actOf(name) })).toHaveAccessibleDescription(
        new RegExp(from.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
      );
    };
    // Findings are lines in Today's output on Home, each opening in place (ESO-101 C2).
    await about("Acme's staging is blocked on an API key from you", "Linear · ENG-412");
    await user.click(screen.getByRole("button", { name: actOf("Four deals have no next step") }));
    await about("Four deals have no next step", "Pipeline check routine");
    await user.click(
      screen.getByRole("button", { name: actOf("Wingtip is hiring 40 sales reps") }), // allow-word: rep
    );
    expect(
      screen.getByRole("button", { name: actOf("Wingtip is hiring 40 sales reps") }), // allow-word: rep
    ).toHaveTextContent("· Estimate");

    await railTo(user, /^Needs you/);
    // One open at a time on Needs you, each opened from its line (ESO-101).
    await about("Which region?", "Weekly prospects routine", true);
    await about(
      "Marcus asked for the revised terms. Which contract should the reply follow?",
      "Gmail",
      true,
    );
    await about("The pipeline read is stuck", "Weekly pipeline read routine", true);
    await about("HubSpot stopped letting Atlas in", "HubSpot", true);
    await about(
      "Email to dan@litware.com: Litware rollout: a next step",
      "Pipeline check routine",
      true,
    );
    await about("Email to priya@acme.com: Re: Acme staging: when can we start?", "Gmail", true);

    // A routine changed in a chat shows no card there (the user, 2026-11-06).
    await openFromRail("Deals gone cold setup");
    await screen.findByRole("heading", { level: 1, name: /Deals gone cold/ });
    expect(screen.queryByRole("region", { name: cardOf("Deals gone cold") })).toBeNull();
  }, 30_000);

  it("has a card of each fix, never called stuck: named for what the user does", async () => {
    const { user } = await openWorld();
    await railTo(user, /^Needs you/);
    for (const [name, kind, fix] of [
      ["The pipeline read is stuck", "Paused", "Try again"],
      ["HubSpot stopped letting Atlas in", "Reconnect", "Reconnect"],
      ["Litware's portal wants a one-time code", "Paused", "Take over"],
      ["Acme's partner portal wants you to sign in", "Paused", "Take over"],
    ] as const) {
      const card = within(await openCard(user, name));
      expect(card.getAllByText(kind)[0]).toBeVisible();
      expect(card.queryByText("Stuck")).toBeNull();
      expect(card.getByRole("button", { name: fix })).toBeVisible();
    }
  }, 30_000);

  it("has a chat's Connect card, a sent card opening in Gmail and one set aside", async () => {
    await openWorld();

    await openFromRail("Contoso opportunities");
    const connect = within(await shownCard("Connect Salesforce"));
    expect(connect.getByRole("button", { name: "Connect" })).toBeVisible();

    await openFromRail("Globex win and Litware");
    const thanks = within(await shownCard("Email to marcus@globex.com: Thank you"));
    expect(thanks.getByRole("link", { name: "Open in Gmail" })).toBeVisible();
    const aside = within(
      screen.getByRole("region", {
        name: cardOf("Email to raj@acme.com: Pilot recap"),
      }),
    );
    expect(aside.queryByRole("button", { name: "Send" })).toBeNull();
  }, 30_000);

  it("has a chat's coding jobs: a card of every state and the card of several jobs", async () => {
    await openWorld();

    await openFromRail("Login redirect loop");
    const working = within(await shownCard("Fix the login redirect loop"));
    expect(working.getByText("Atlas's coding agent · Coding job")).toBeVisible();
    expect(working.getAllByRole("status")[0]).toHaveTextContent("Working");
    expect(working.getByText("+18")).toBeVisible();
    expect(working.getByRole("button", { name: "Stop" })).toBeVisible();
    expect(working.getByRole("button", { name: "Open" })).toBeVisible();
    const done = within(screen.getByRole("region", { name: "Add a test for the session cookie" }));
    expect(done.getAllByRole("status")[0]).toHaveTextContent("Done");
    expect(done.getByRole("link", { name: "View PR" })).toBeVisible();
    expect(done.getByRole("button", { name: "View login-times.png" })).toBeVisible();
    expect(done.getByText(/login-times\.csv · 2 KB/)).toBeVisible();
    const [started, ended] = screen.getAllByRole("region", { name: "3 coding jobs" });
    const states = (group: HTMLElement | undefined) =>
      within(group ?? document.body)
        .getAllByRole("group")
        .map((row) => within(row).getByRole("status").textContent);
    expect(states(started)).toEqual(["Starting", "Working", "Failed"]);
    expect(states(ended)).toEqual(["Stopped", "Outcome unknown", "Done"]);
    expect(within(ended ?? document.body).getByText("PR · Merged")).toBeVisible();
  });

  it("has the cards Dana dismissed on What Atlas did, each with Bring back", async () => {
    const { user } = await openWorld();
    await searchTo(user, "What Atlas did");
    const dismissed = within(await shownCard("Dismissed"));
    for (const name of ["Fabrikam might renew early", "Send Sam the pricing sheet"])
      expect(
        within(dismissed.getByRole("listitem", { name })).getByRole("button", {
          name: "Bring back",
        }),
      ).toBeVisible();
  }, 30_000);

  it("has one line of money on Home: what was realized this month, over what is in play", async () => {
    await openWorld();

    expect(
      await screen.findByRole("group", {
        name: "Realized this month · Grow $5,000 · 14 answers",
      }),
    ).toBeVisible();
    expect(screen.queryByText(/^In play ·/)).toBeNull();
  });

  it("has a call the engine wrote up, whose promises, thumbs and rewrite go to the engine", async () => {
    const { engine, user } = await openWorld({ meetings: "engine" });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
    const writeUp = within(await shownCard("Write-up"));
    await user.click(
      await writeUp.findByRole("button", {
        name: "Ask Atlas to do it: Send the multi-year price in writing",
      }),
    );
    await writeUp.findByText("Atlas is on it");
    await user.click(writeUp.getByRole("button", { name: "Good" }));
    await user.click(await screen.findByRole("button", { name: "Show" }));
    const [speaker] = await screen.findAllByRole("button", {
      name: "Speaker 2",
    });
    if (speaker) await user.click(speaker);
    await user.type(screen.getByLabelText("Who is Speaker 2"), "Priya{Enter}");
    await user.click(await screen.findByRole("button", { name: "Rewrite the write-up" }));
    expect(
      await writeUp.findByText("Atlas rewrote this from the corrected transcript."),
    ).toBeVisible();
    expect(engine.requests.map((r) => r.method)).toEqual(
      expect.arrayContaining(["write_up.tell", "write_up.rate", "write_up.rewrite"]),
    );
  });
});
