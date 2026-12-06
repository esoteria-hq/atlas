// The receipt an update writes before it installs, read back at the next launch: a receipt an
// older or broken app left is no receipt, so no "the update did not finish" shows for it. And
// the server's compatibility answer, where only the oldest desktop version it takes is read.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readCompatibility, readStamp, updateReceipt } from "../../src/main/update-runtime";

vi.mock("electron", () => ({
  app: { on: vi.fn() },
  autoUpdater: { on: vi.fn() },
  BrowserWindow: {},
  ipcMain: {},
  powerMonitor: {},
  shell: {},
}));
vi.mock("electron-updater", () => ({ default: {} }));

const COMMIT = "a".repeat(40);
const home = () => mkdtempSync(join(tmpdir(), "atlas-receipt-"));

describe("this build's stamp", () => {
  const stamp = (fields: object) =>
    JSON.stringify({
      version: "0.5.0",
      commit: COMMIT,
      builtAt: "2026-11-25T08:00:00Z",
      ...fields,
    });

  it("carries what is new in this build, as the release wrote it", () => {
    const notes = {
      new: [{ name: "Notes", sentence: "Atlas says what's new." }],
      fixed: [],
      more_fixes: 0,
    };
    expect(readStamp(stamp({ notes }), "0.5.0")).toEqual({
      commit: COMMIT,
      builtAt: Date.parse("2026-11-25T08:00:00Z"),
      notes: { new: notes.new, fixed: [], moreFixes: 0 },
      appId: null,
    });
  });

  it("a stamp without notes, or with notes it can't read, is still this build's", () => {
    expect(readStamp(stamp({}), "0.5.0")).toMatchObject({ commit: COMMIT, notes: null });
    expect(readStamp(stamp({ notes: "New things" }), "0.5.0")).toMatchObject({ notes: null });
  });

  it("names the app as Windows knows it, the installer's shortcut's app id", () => {
    expect(readStamp(stamp({ appId: "ai.esoteria.atlas" }), "0.5.0")).toMatchObject({
      appId: "ai.esoteria.atlas",
    });
    expect(readStamp(stamp({}), "0.5.0")).toMatchObject({ appId: null });
  });

  it("another version's stamp is none", () => {
    expect(readStamp(stamp({}), "0.4.2")).toBeNull();
  });
});

describe("the update receipt", () => {
  it("reads back what was written, and nothing once it is cleared", () => {
    const receipt = updateReceipt(home());
    expect(receipt.read()).toBeNull();
    receipt.write({ version: "0.5.0", commit: COMMIT });
    expect(receipt.read()).toEqual({ version: "0.5.0", commit: COMMIT });
    receipt.write(null);
    expect(receipt.read()).toBeNull();
  });

  it.each([
    ["not JSON", "{ not json"],
    ["an empty object", "{}"],
    ["a list", '["0.5.0"]'],
    ["text", '"0.5.0"'],
    ["a version that is not text", JSON.stringify({ version: 5, commit: COMMIT })],
    ["no commit", JSON.stringify({ version: "0.5.0" })],
  ])("a receipt an older or broken app left is no receipt: %s", (_, contents) => {
    const folder = home();
    writeFileSync(join(folder, "update-receipt.json"), contents);
    expect(updateReceipt(folder).read()).toBeNull();
  });
});

describe("the server's compatibility answer", () => {
  const SERVER = { serverUrl: "https://atlas.esoteria.ai", token: "mac-key" };
  const answering = (body: string) =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(body, { status: 200 })),
    );
  afterEach(() => vi.unstubAllGlobals());

  it("gives the oldest desktop version the server takes", async () => {
    answering(JSON.stringify({ min_version: "0.4.0", version: "0.6.0", build: null }));
    expect((await readCompatibility(SERVER))?.min_version).toBe("0.4.0");
  });

  it("gives it even when the server's own version is missing, as the updater reads only it", async () => {
    answering(JSON.stringify({ min_version: "0.4.0" }));
    expect((await readCompatibility(SERVER))?.min_version).toBe("0.4.0");
  });

  it("gives the server's own version, which updating a Self-hosted Atlas compares, or null", async () => {
    answering(JSON.stringify({ min_version: "0.4.0", version: "0.6.0", build: null }));
    expect((await readCompatibility(SERVER))?.version).toBe("0.6.0");
    answering(JSON.stringify({ min_version: "0.4.0", version: 6 }));
    expect(await readCompatibility(SERVER)).toEqual({ min_version: "0.4.0", version: null });
  });

  it.each([
    ["not JSON", "<html>Bad gateway</html>"],
    ["null", "null"],
    ["a list", JSON.stringify(["0.4.0"])],
    ["no oldest version", JSON.stringify({ version: "0.6.0" })],
    ["an oldest version that isn't text", JSON.stringify({ min_version: 4 })],
    ["an oldest version that isn't a version", JSON.stringify({ min_version: "soon" })],
  ])("is none for an answer in another shape: %s", async (_, body) => {
    answering(body);
    expect(await readCompatibility(SERVER)).toBeNull();
  });
});
