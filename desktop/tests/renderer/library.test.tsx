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

const libraryRow = () =>
  within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
    name: "Library",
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
  it("opens from its rail row, no longer in the account menu, and unites briefs, artifacts, and apps", async () => {
    const { user } = await openMainWindow({ engine: seedEngine() });
    const menu = await openAccountMenu(user);
    expect(within(menu).queryByRole("menuitem", { name: "Library" })).toBeNull();
    await user.keyboard("{Escape}");
    await user.click(libraryRow());
    expect(libraryRow()).toHaveAttribute("aria-current", "page");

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

  it("toggles Grid and List views, pins items, and starts a new piece in Make from Create", async () => {
    const { user } = await openMainWindow({ engine: seedEngine() });
    await user.click(libraryRow());
    await waitFor(() => expect(document.querySelectorAll("[data-library-item]")).toHaveLength(5));

    await user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByRole("radio", { name: "List" })).toBeChecked();

    await user.click(screen.getByRole("button", { name: /^Pin Acme Renewal/ }));
    expect(await screen.findByRole("region", { name: "Pinned" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "New" }));
    await user.click(await screen.findByRole("menuitem", { name: "Deck" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
    expect(screen.getByRole("button", { name: /: Deck$/ })).toBeVisible();
  });
});
