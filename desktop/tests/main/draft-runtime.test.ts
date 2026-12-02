// Before a quit or an update, main asks the main window to save its drafts. A page that heard may
// take its time; one that says nothing, or whose process is gone, holds up nothing.
import type { BrowserWindow } from "electron";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
// Each test starts its own main: one answers each channel once.
let { SaveNotAnswered } = await import("../../src/main/drafts");

const heard = new Map<string, (event: { sender: unknown }, ...args: unknown[]) => void>();

vi.mock("electron", () => ({
  BrowserWindow: {},
  ipcMain: {
    handle: () => undefined,
    on: (channel: string, listener: (event: { sender: unknown }, ...args: unknown[]) => void) =>
      heard.set(channel, listener),
  },
}));

let { startDrafts } = await import("../../src/main/draft-runtime");

function mainWindow({ gone = false }: { gone?: boolean } = {}) {
  const asked: string[] = [];
  const webContents = {
    isDestroyed: () => false,
    isCrashed: () => gone,
    send: (_channel: string, id: string) => asked.push(id),
  };
  // Only what startDrafts touches of a BrowserWindow.
  const window = { isDestroyed: () => false, webContents } as unknown as BrowserWindow;
  const page = {
    asked,
    heard: () => heard.get("atlas:update-preparing")?.({ sender: webContents }, asked.at(-1)),
    saved: (error: string | null = null) =>
      heard.get("atlas:update-prepared")?.({ sender: webContents }, asked.at(-1), error),
  };
  return { save: startDrafts(window), page };
}

/** How a save ended: "saved", or the error it gave up with. */
const outcome = (save: Promise<void>) =>
  save.then(
    () => "saved" as const,
    (error: unknown) => error,
  );

describe("saving the main window's drafts before a quit or an update", () => {
  beforeEach(async () => {
    heard.clear();
    vi.resetModules();
    ({ SaveNotAnswered } = await import("../../src/main/drafts"));
    ({ startDrafts } = await import("../../src/main/draft-runtime"));
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("a page that heard the ask may take its time: its drafts are saved before the quit goes on", async () => {
    const { save, page } = mainWindow();
    const done = outcome(save());
    page.heard();
    await vi.advanceTimersByTimeAsync(60_000);
    page.saved();
    expect(await done).toBe("saved");
  });

  it("a page that says nothing is not answering, so the save gives up as unanswered", async () => {
    const { save, page } = mainWindow();
    const done = outcome(save());
    await vi.advanceTimersByTimeAsync(10_000);
    expect(page.asked).toHaveLength(1);
    expect(await done).toBeInstanceOf(SaveNotAnswered);
  });

  it("a page that heard but never finishes gives up as unanswered in the end", async () => {
    const { save, page } = mainWindow();
    const done = outcome(save());
    page.heard();
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(await done).toBeInstanceOf(SaveNotAnswered);
  });

  it("a page whose process is gone holds nothing unsaved, so nothing is asked", async () => {
    const { save, page } = mainWindow({ gone: true });
    expect(await outcome(save())).toBe("saved");
    expect(page.asked).toEqual([]);
  });

  it("a page that couldn't save says why, and that is no unanswered save", async () => {
    const { save, page } = mainWindow();
    const done = outcome(save());
    page.heard();
    page.saved("The disk is full.");
    const error = await done;
    expect(error).toBeInstanceOf(Error);
    expect(error).not.toBeInstanceOf(SaveNotAnswered);
    expect(error).toHaveProperty("message", "The disk is full.");
  });
});
