// Moving around Atlas by voice (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md): on
// every screen but a takeover, a page's name said over Atlas's window opens it, alone or after a
// way of going there ("open Approvals", "go to the Rolodex", "show me Routines"). A question is
// asked, never a page opened: "What did you do today?" gets an answer, "open What Atlas did" the
// page (ESO-159). A page's own phrase with the same words comes first.
import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("a page's name, said", () => {
  it.each([
    ["open needs you", "Needs you", "Opening Needs you."],
    // The old name is heard too (ESO-101).
    ["open Approvals", "Needs you", "Opening Needs you."],
    ["open what Atlas did", "What Atlas did", "Opening What Atlas did."],
    ["open what Atlas knows", "What Atlas knows", "Opening What Atlas knows."],
    ["Go to the Rolodex.", "Rolodex", "Opening Rolodex."],
    ["show me routines", "Routines", "Opening Routines."],
    ["take me to my calendar", /^Calendar/, "Opening Calendar."],
    ["Connectors", "Connectors", "Opening Connectors."],
    ["open the settings page", "Settings", "Opening Settings."],
    ["open documents", "Documents", "Opening Documents."],
  ])("“%s” opens %s at once", async (words, heading: string | RegExp, notice) => {
    const { say } = await openMainWindow();

    expect(await say(words)).toMatchObject({ kind: "acted", notice });
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
  });

  it("“go home” comes back to Home from another page", async () => {
    const { user, say } = await openMainWindow();
    await railTo(user, "Routines");
    await screen.findByRole("heading", { level: 1, name: "Routines" });

    expect(await say("go home")).toMatchObject({ kind: "acted", notice: "Opening Home." });
    expect(screen.getByRole("button", { name: "Home" })).toHaveAttribute("aria-current", "page");
  });

  it("words that only start like going somewhere are no page's name, nor a bare “what did you do?”", async () => {
    const engine = new FakeEngine();
    const { say } = await openMainWindow({ engine });

    expect(await say("open the pipeline")).toEqual({ kind: "sent", to: "new-chat" });
    // In a chat it asks about the chat's own work.
    expect(await say("What did you do?")).toEqual({ kind: "sent", to: "chat" });
    expect(engine.reader.asked).toEqual(["open the pipeline", "What did you do?"]);
  });
});

// Home's own "What did you do today?" is asked too (say-phrases-pages.test.tsx).
describe("a question, said", () => {
  it.each([
    ["What did you do this week?", "What Atlas did"],
    ["What do you know about me?", "What Atlas knows"],
    ["What needs me?", "Needs you"],
  ])("“%s” is asked in a new chat and opens no page", async (words, page) => {
    const engine = new FakeEngine();
    const { say } = await openMainWindow({ engine });

    expect(await say(words)).toEqual({ kind: "sent", to: "new-chat" });
    expect((await engine.nextRun()).prompt).toBe(words);
    expect(screen.queryByRole("heading", { level: 1, name: page })).toBeNull();
  });
});

it("a takeover has no page names to say: Onboarding stays put", async () => {
  const computer = new FakeComputer({ onboarded: false });
  computer.allowAll();
  const { say } = await openMainWindow({ computer });
  expect(screen.queryByRole("navigation", { name: "Atlas" })).toBeNull();

  expect(await say("open Approvals")).toEqual({ kind: "unhandled" });
  expect(screen.queryByRole("heading", { level: 1, name: "Needs you" })).toBeNull();
});
