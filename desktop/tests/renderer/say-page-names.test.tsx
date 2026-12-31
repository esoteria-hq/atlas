// Moving around Atlas by voice (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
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
    ["open Approvals", "Needs you", "Opening Needs you."],
    ["open Activity", "Activity", "Opening Activity."],
    ["open what Atlas did", "Activity", "Opening Activity."],
    ["open what Atlas knows", "What Atlas knows", "Opening What Atlas knows."],
    ["Go to People.", "People", "Opening People."],
    ["show me routines", "Routines", "Opening Routines."],
    ["take me to my calendar", /^Calendar/, "Opening Calendar."],
    ["Connectors", "Plugins", "Opening Connectors."],
    ["open the settings page", "Settings", "Opening Settings."],
    ["open documents", "Documents", "Opening Documents."],
  ])("“%s” opens %s at once", async (words, heading: string | RegExp, notice) => {
    const { say } = await openMainWindow();

    expect(await say(words)).toMatchObject({ kind: "acted", notice });
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
  });

  it("“open connectors” stands on Plugins' Connectors tab", async () => {
    const { say } = await openMainWindow();
    await say("open connectors");
    expect(await screen.findByRole("tab", { name: /^Connectors/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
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
    expect(await say("What did you do?")).toEqual({ kind: "sent", to: "chat" });
    expect(engine.reader.asked).toEqual(["open the pipeline", "What did you do?"]);
  });
});

describe("a question, said", () => {
  it.each([
    ["What did you do this week?", "Activity"],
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
