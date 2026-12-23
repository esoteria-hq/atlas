import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it, vi } from "vitest";
import { fromAtlas } from "./from-atlas";

const home = mkdtempSync(join(tmpdir(), "atlas-writing-edge-"));
const handled = new Map<string, (...args: unknown[]) => unknown>();
vi.mock("../../src/main/atlas-home", () => ({ atlasHome: () => home }));
vi.mock("../../src/main/connection", () => ({
  readConnection: () => ({ serverUrl: "https://example.invalid", token: "fixture" }),
}));
vi.mock("electron", () => ({
  app: { isPackaged: true },
  ipcMain: {
    handle: (channel: string, handler: (...args: unknown[]) => unknown) =>
      handled.set(channel, handler),
  },
}));

it("Dictate sees changes only from validated Atlas settings and loses them on reset", async () => {
  const platform = Object.getOwnPropertyDescriptor(process, "platform");
  try {
    Object.defineProperty(process, "platform", { value: "darwin" });
    const { answerWritingPreferences, polishDictation } =
      await import("../../src/main/writing-preferences");
    answerWritingPreferences();
    const read = handled.get("atlas:writing-read");
    const save = handled.get("atlas:writing-save");
    const prefs = { apps: "Notes", spellings: "atlas labs => Atlas Labs" };
    expect(() => read?.({})).toThrow();
    expect(await read?.(fromAtlas())).toEqual({ apps: "", spellings: "" });
    expect(() => save?.({}, prefs)).toThrow();
    expect(await save?.(fromAtlas(), { apps: "Notes", spellings: [] })).toBeTypeOf("string");
    expect(polishDictation("atlas labs", "Notes")).toBe("atlas labs");
    expect(await save?.(fromAtlas(), prefs)).toBeNull();
    expect(polishDictation("atlas labs", "Notes")).toBe("Atlas Labs");
    await handled.get("atlas:writing-forget")?.(fromAtlas());
    expect(polishDictation("atlas labs", "Notes")).toBe("atlas labs");
    expect(await save?.(fromAtlas(), prefs)).toBeTypeOf("string");
  } finally {
    if (platform) Object.defineProperty(process, "platform", platform);
  }
});
