// The Library, reached from Make: search, the Pinned shelf, several files downloaded at once, and
// older items a page at a time.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BatchDownloadFile } from "../../src/preload/edges/files";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { FakeEngine } from "./fake-engine";
import { acrossChats } from "./make-sites-fixtures";
import { makeBox, openMake, publish } from "./make-world";
import { atMidday } from "./midday";

atMidday();

afterEach(() => {
  resetSyncState();
  acrossChats(null);
  vi.useRealTimers();
});

const libraryItems = () => [...document.querySelectorAll<HTMLElement>("[data-library-item]")];

async function openMakeLibrary(engine = new FakeEngine()) {
  const opened = await openMake(engine);
  await opened.user.click(
    within(screen.getByRole("main")).getByRole("button", { name: "Library" }),
  );
  await screen.findByRole("region", { name: "Library" });
  return opened;
}

describe("the Library from Make", () => {
  it("keeps one library: Make's key opens it, and Create starts a piece there", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "Q4 summary.pdf", kind: "pdf" });
    const { user } = await openMakeLibrary(engine);

    expect(screen.getByRole("heading", { level: 1, name: "Library" })).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "Say what to make" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "New" }));
    await user.click(await screen.findByRole("menuitem", { name: "Document" }));
    expect(makeBox()).toBeVisible();
  });

  it("opens a file Make's own gallery leaves out", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "schema.json", kind: "text" });
    const { user } = await openMakeLibrary(engine);

    await user.click(await screen.findByRole("button", { name: /^(File )?schema/ }));
    expect(await screen.findByRole("heading", { level: 1, name: /schema/ })).toBeVisible();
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
    expect(screen.getByText(/Nothing in your library matches/)).toBeVisible();
  });

  it("renders synced Pinned shelf at the top without duplicating pinned items below", async () => {
    const engine = new FakeEngine();
    publish(engine, { name: "First brief.pdf", kind: "pdf" });
    publish(engine, { name: "Second deck.pptx", kind: "office" });
    const { user } = await openMakeLibrary(engine);

    await waitFor(() => expect(libraryItems()).toHaveLength(2));
    const firstTile = libraryItems()[0];
    expect(firstTile).toBeDefined();
    await user.click(within(firstTile as HTMLElement).getByRole("button", { name: /^Pin / }));

    const pinnedShelf = await screen.findByRole("region", { name: "Pinned" });
    expect(within(pinnedShelf).getAllByRole("listitem")).toHaveLength(1);
    expect(libraryItems()).toHaveLength(2);

    const todayShelf = screen.getByRole("region", { name: "Today" });
    expect(within(todayShelf).getAllByRole("listitem")).toHaveLength(1);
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

    await user.click(screen.getByRole("button", { name: "Download all · 2" }));
    await waitFor(() => expect(saveBatchToDownloads).toHaveBeenCalledTimes(1));
    expect(saveBatchToDownloads.mock.calls[0]?.[0]).toBe("Atlas Library");
    const allNames = (saveBatchToDownloads.mock.calls[0]?.[1] ?? [])
      .map((file) => file.name)
      .sort();
    expect(allNames).toEqual([".env.production", "Quarterly plan.pdf"]);

    const selectButton = within(libraryItems()[0] as HTMLElement).getByRole("button", {
      name: /^Select /,
    });
    await user.click(selectButton);
    expect(screen.getByRole("button", { name: "Download selected · 1" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Download selected · 1" }));
    await waitFor(() => expect(saveBatchToDownloads).toHaveBeenCalledTimes(2));
    expect(saveBatchToDownloads.mock.calls[1]?.[1]).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Clear selection" }));
    expect(screen.getByRole("button", { name: "Download all · 2" })).toBeVisible();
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

    const loadOlder = screen.getByRole("button", { name: "Load older · 3 more" });
    expect(loadOlder).toBeVisible();

    await user.click(loadOlder);
    await waitFor(() => expect(libraryItems()).toHaveLength(27));
    expect(screen.queryByRole("button", { name: /Load older/ })).toBeNull();
  });
});
