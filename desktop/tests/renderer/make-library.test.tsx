// Unified Library inside Work > Make: Create | Library toggle, ⌘K shortcut, 7 tabs, always-on
// search, synced Pinned shelf, rich hover previews, multi-select bulk download, and pagination.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BatchDownloadFile } from "../../src/preload/edges/files";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { FakeEngine } from "./fake-engine";
import { acrossChats } from "./make-sites-fixtures";
import { makeBox, openMake, publish } from "./make-world";
import { atMidday } from "./midday";
import { openMainWindow } from "./open-main-window";

atMidday();

afterEach(() => {
  resetSyncState();
  acrossChats(null);
  vi.useRealTimers();
});

const libraryItems = () => [...document.querySelectorAll<HTMLElement>("[data-library-item]")];
const palette = () => screen.getByRole("dialog", { name: "Search" });
const paletteResults = () => within(palette()).getByRole("listbox", { name: "Results" });

async function openMakeLibrary(engine = new FakeEngine()) {
  const opened = await openMake(engine);
  const switcher = screen.getByRole("tablist", { name: "Make view" });
  await opened.user.click(within(switcher).getByRole("tab", { name: "Library" }));
  await screen.findByRole("region", { name: "Library" });
  return opened;
}

describe("Make Unified Library", () => {
  it("defaults to Create with prompt box, and switching to Library hides it and shows 7 tabs + search", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Q4 summary.pdf", kind: "pdf" });
    const { user } = await openMake(engine);

    const switcher = screen.getByRole("tablist", { name: "Make view" });
    expect(within(switcher).getByRole("tab", { name: "Create" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(makeBox()).toBeVisible();
    expect(document.querySelector("[data-make-prompts]")).not.toBeNull();

    await user.click(within(switcher).getByRole("tab", { name: "Library" }));
    expect(within(switcher).getByRole("tab", { name: "Library" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.queryByRole("textbox", { name: "Say what to make" })).toBeNull();
    expect(document.querySelector("[data-make-prompts]")).toBeNull();

    expect(screen.getByRole("textbox", { name: "Find in library" })).toBeVisible();
    const categories = screen.getByRole("tablist", { name: "Library categories" });
    expect(
      within(categories)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["All", "Apps", "Canvases", "Docs", "Media", "Files", "Links"]);

    await user.click(within(switcher).getByRole("tab", { name: "Create" }));
    expect(makeBox()).toBeVisible();
  });

  it("opens directly in Library mode via ⌘K > Library", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Launch notes.md", kind: "markdown" });
    const { user } = await openMainWindow({ engine });

    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(within(palette()).getByRole("combobox", { name: "Search" }), "Library");
    const option = await within(paletteResults()).findByRole("option", { name: /^Library/ });
    await user.click(option);

    await screen.findByRole("region", { name: "Library" });
    expect(screen.queryByRole("textbox", { name: "Say what to make" })).toBeNull();
    expect(screen.getByRole("textbox", { name: "Find in library" })).toBeVisible();
    await waitFor(() => expect(libraryItems()).toHaveLength(1));
  });

  it("filters across all 7 tabs including dotfiles under Files and Drive/external links under Links", async () => {
    const engine = new FakeEngine();
    const nowSec = Math.floor(Date.now() / 1000);
    acrossChats([
      {
        id: "job-1",
        session_id: "chat-app",
        title: "Build billing portal",
        agent: "atlas",
        where: "cloud_computer",
        project: "billing-portal",
        state: "done",
        started_at: nowSec - 10,
      },
    ]);
    publish(engine, { name: "Executive board.canvas", kind: "canvas", created_at: nowSec - 20 });
    publish(engine, {
      name: "Renewal deck.pptx",
      kind: "office",
      created_at: nowSec - 30,
      drive_file: {
        provider: "google",
        account: "user@acme.com",
        app: "Google Slides",
        link: "https://docs.google.com/presentation/d/abc123",
      },
    });
    publish(engine, { name: "Hero banner.png", kind: "image", created_at: nowSec - 40 });
    publish(engine, { name: ".env.local", kind: "other", created_at: nowSec - 50 });
    publish(engine, { name: "schema.json", kind: "text", created_at: nowSec - 60 });
    publish(engine, {
      name: "Roadmap.url",
      kind: "other",
      media_type: "text/uri-list",
      source_path: "https://linear.app/atlas/roadmap",
      created_at: nowSec - 70,
    });

    const { user } = await openMakeLibrary(engine);
    const categories = screen.getByRole("tablist", { name: "Library categories" });
    await waitFor(() => expect(libraryItems().length).toBeGreaterThanOrEqual(7));

    await user.click(within(categories).getByRole("tab", { name: "Apps" }));
    expect(libraryItems().map((el) => el.textContent)).toEqual([
      expect.stringContaining("billing-portal"),
    ]);

    await user.click(within(categories).getByRole("tab", { name: "Canvases" }));
    expect(libraryItems().map((el) => el.textContent)).toEqual([
      expect.stringContaining("Executive board"),
    ]);

    await user.click(within(categories).getByRole("tab", { name: "Docs" }));
    expect(libraryItems().map((el) => el.textContent)).toEqual([
      expect.stringContaining("Renewal deck"),
    ]);

    await user.click(within(categories).getByRole("tab", { name: "Media" }));
    expect(libraryItems().map((el) => el.textContent)).toEqual([
      expect.stringContaining("Hero banner"),
    ]);

    await user.click(within(categories).getByRole("tab", { name: "Files" }));
    const fileTexts = libraryItems().map((el) => el.textContent ?? "");
    expect(fileTexts).toHaveLength(2);
    expect(fileTexts.some((t) => t.includes(".env.local"))).toBe(true);
    expect(fileTexts.some((t) => t.includes("schema.json"))).toBe(true);

    await user.click(within(categories).getByRole("tab", { name: "Links" }));
    const linkTexts = libraryItems().map((el) => el.textContent ?? "");
    expect(linkTexts).toHaveLength(2);
    expect(linkTexts.some((t) => t.includes("docs.google.com"))).toBe(true);
    expect(linkTexts.some((t) => t.includes("linear.app"))).toBe(true);
  });

  it("keeps instant search always visible and functional even with only 2 items", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Alpha forecast.xlsx", kind: "office" });
    publish(engine, { name: "Beta design.png", kind: "image" });
    const { user } = await openMakeLibrary(engine);

    await waitFor(() => expect(libraryItems()).toHaveLength(2));
    const search = screen.getByRole("textbox", { name: "Find in library" });
    expect(search).toBeVisible();

    await user.type(search, "alpha");
    expect(libraryItems()).toHaveLength(1);
    expect(libraryItems()[0]).toHaveTextContent("Alpha forecast");

    await user.clear(search);
    await user.type(search, "does-not-exist");
    expect(libraryItems()).toHaveLength(0);
    expect(screen.getByText("No library items match that search.")).toBeVisible();
  });

  it("renders synced Pinned shelf at the top without duplicating pinned items below", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "First brief.pdf", kind: "pdf" });
    publish(engine, { name: "Second deck.pptx", kind: "office" });
    const { user } = await openMakeLibrary(engine);

    await waitFor(() => expect(libraryItems()).toHaveLength(2));
    const firstTile = libraryItems()[0];
    expect(firstTile).toBeDefined();
    await user.click(within(firstTile as HTMLElement).getByRole("button", { name: "Pin item" }));

    const pinnedShelf = await screen.findByRole("region", { name: "Pinned" });
    expect(within(pinnedShelf).getAllByRole("listitem")).toHaveLength(1);
    expect(libraryItems()).toHaveLength(2);

    const todayShelf = screen.getByRole("region", { name: "Today" });
    expect(within(todayShelf).getAllByRole("listitem")).toHaveLength(1);
  });

  it("shows rich hover preview popover with title, metadata, video indicator, and visibility", async () => {
    const engine = new FakeEngine();
    publish(engine, {
      name: "Product walkthrough.mp4",
      kind: "video",
      size: 4_096,
      drive_file: {
        provider: "google",
        account: "user@acme.com",
        app: "Google Drive",
        link: "https://drive.google.com/file/d/walkthrough",
      },
    });
    const { user } = await openMakeLibrary(engine);
    const categories = screen.getByRole("tablist", { name: "Library categories" });
    await user.click(within(categories).getByRole("tab", { name: "Media" }));

    await waitFor(() => expect(libraryItems()).toHaveLength(1));
    const tile = libraryItems()[0] as HTMLElement;
    expect(tile.querySelector("[data-library-preview]")).toBeNull();

    await user.hover(tile);
    const preview = tile.querySelector("[data-library-preview]");
    expect(preview).not.toBeNull();
    expect(preview).toHaveTextContent("Product walkthrough");
    expect(preview).toHaveTextContent("Video preview");
    expect(preview).toHaveTextContent("Video · 4 KB");
    expect(preview).toHaveTextContent("Shared");

    await user.unhover(tile);
    expect(tile.querySelector("[data-library-preview]")).toBeNull();
  });

  it("supports multi-select and bulk Download all / Download selected with preserved filenames", async () => {
    const engine = new FakeEngine();
    const first = publish(engine, { name: "Quarterly plan.pdf", kind: "pdf" });
    const second = publish(engine, { name: ".env.production", kind: "other" });
    engine.publishedBytes.set(first.id, new Uint8Array([1, 2, 3]));
    engine.publishedBytes.set(second.id, new Uint8Array([4, 5, 6]));

    const saveBatchToDownloads = vi.fn(
      async (folderName: string, files: readonly BatchDownloadFile[]) => ({
        folder: `/Users/you/Downloads/${folderName}`,
        saved: files.length,
        paths: files.map((file) => `/Users/you/Downloads/${folderName}/${file.name}`),
      }),
    );

    const { user } = await openMakeLibrary(engine);
    window.atlas.files.saveBatchToDownloads = saveBatchToDownloads;
    await waitFor(() => expect(libraryItems()).toHaveLength(2));

    await user.click(screen.getByRole("button", { name: "Download all (2)" }));
    await waitFor(() => expect(saveBatchToDownloads).toHaveBeenCalledTimes(1));
    expect(saveBatchToDownloads.mock.calls[0]?.[0]).toBe("Atlas Library");
    const allNames = (saveBatchToDownloads.mock.calls[0]?.[1] ?? [])
      .map((file) => file.name)
      .sort();
    expect(allNames).toEqual([".env.production", "Quarterly plan.pdf"]);

    const selectButton = within(libraryItems()[0] as HTMLElement).getByRole("button", {
      name: "Select item",
    });
    await user.click(selectButton);
    expect(screen.getByRole("button", { name: "Download selected (1)" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Download selected (1)" }));
    await waitFor(() => expect(saveBatchToDownloads).toHaveBeenCalledTimes(2));
    expect(saveBatchToDownloads.mock.calls[1]?.[1]).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Clear selection" }));
    expect(screen.getByRole("button", { name: "Download all (2)" })).toBeVisible();
  });

  it("paginates items past 24 and reveals older items via Load older", async () => {
    const engine = new FakeEngine();
    const nowSec = Math.floor(Date.now() / 1000);
    for (let i = 1; i <= 27; i += 1) {
      publish(engine, {
        name: `Artifact ${String(i).padStart(2, "0")}.pdf`,
        kind: "pdf",
        created_at: nowSec - i * 120,
      });
    }

    const { user } = await openMakeLibrary(engine);
    await waitFor(() => expect(libraryItems()).toHaveLength(24));

    const loadOlder = screen.getByRole("button", { name: "Load older (3 more)" });
    expect(loadOlder).toBeVisible();

    await user.click(loadOlder);
    await waitFor(() => expect(libraryItems()).toHaveLength(27));
    expect(screen.queryByRole("button", { name: /Load older/ })).toBeNull();
  });
});
