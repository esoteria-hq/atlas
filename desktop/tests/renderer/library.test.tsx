import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { FakeEngine } from "./fake-engine";
import { acrossChats } from "./make-sites-fixtures";
import { publish } from "./make-world";
import { openAccountMenu, openMainWindow } from "./open-main-window";

afterEach(() => {
  resetSyncState();
  acrossChats(null);
});

function seedEngine() {
  const engine = new FakeEngine();
  const nowSec = Math.floor(Date.now() / 1000);
  publish(engine, { name: "Acme Renewal.pptx", kind: "office", created_at: nowSec - 30 });
  publish(engine, { name: "Pipeline Board.canvas", kind: "canvas", created_at: nowSec - 60 });
  publish(engine, { name: "Hero Banner.png", kind: "image", created_at: nowSec - 90 });
  acrossChats([
    {
      id: "job-1",
      session_id: "chat-app",
      title: "Build pricing calculator",
      agent: "atlas",
      where: "cloud_computer",
      project: "pricing-calculator",
      state: "done",
      started_at: nowSec - 120,
    },
  ]);
  engine.handlers["document.list"] = (_, { answer }) =>
    answer({
      today: "2026-12-20",
      documents: [
        {
          id: "brief-1",
          kind: "morning",
          title: "Morning brief",
          preview: "3 meetings today and 2 deals waiting on follow-up.",
          for_date: "2026-12-20",
          created_at: nowSec - 15,
          task_id: "task-brief-1",
          read_at: null,
        },
      ],
    });
  return engine;
}

describe("Unified Library page", () => {
  it("opens from the bottom-left account menu and unites briefs, artifacts, and apps", async () => {
    const { user } = await openMainWindow({ engine: seedEngine() });
    const menu = await openAccountMenu(user);
    await user.click(within(menu).getByRole("menuitem", { name: "Library" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Library" })).toBeVisible();
    await waitFor(() => expect(document.querySelectorAll("[data-library-item]")).toHaveLength(5));

    const tabs = screen.getByRole("tablist", { name: "Library categories" });
    await user.click(within(tabs).getByRole("tab", { name: /^Briefs/ }));
    expect(document.querySelectorAll("[data-library-item]")).toHaveLength(1);

    await user.click(within(tabs).getByRole("tab", { name: /^Canvases/ }));
    expect(document.querySelectorAll("[data-library-item]")).toHaveLength(1);

    await user.click(within(tabs).getByRole("tab", { name: /^Apps/ }));
    expect(document.querySelectorAll("[data-library-item]")).toHaveLength(1);

    await user.click(within(tabs).getByRole("tab", { name: /^All/ }));
    expect(document.querySelectorAll("[data-library-item]")).toHaveLength(5);
  });

  it("toggles Grid and List views, pins items, and jumps to Make from Make new chips", async () => {
    const { user } = await openMainWindow({ engine: seedEngine() });
    const menu = await openAccountMenu(user);
    await user.click(within(menu).getByRole("menuitem", { name: "Library" }));
    await waitFor(() => expect(document.querySelectorAll("[data-library-item]")).toHaveLength(5));

    await user.click(screen.getByRole("button", { name: "List view" }));
    expect(screen.getByRole("button", { name: "List view" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: /^Pin Acme Renewal/ }));
    expect(await screen.findByRole("region", { name: "Pinned" })).toBeVisible();

    const strip = screen.getByLabelText("Make something new");
    await user.click(within(strip).getByRole("button", { name: "Deck" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
    expect(screen.getByRole("button", { name: /: Deck$/ })).toBeVisible();
  });
});
