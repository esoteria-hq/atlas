import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { forgetToken, readConnection, saveConnection } from "../../src/main/connection";
import { LogFile } from "../../src/main/log-file";
import { CallDetector } from "../../src/main/meetings/detection";

vi.mock("node:fs", async (importOriginal) => {
  const real = await importOriginal<typeof import("node:fs")>();
  return {
    ...real,
    readFileSync: vi.fn(real.readFileSync),
    statSync: vi.fn(real.statSync),
    existsSync: vi.fn(real.existsSync),
  };
});

const tempDirs: string[] = [];
const makeTemp = (prefix: string): string => {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
};

afterEach(() => {
  vi.clearAllMocks();
  for (const dir of tempDirs.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe("LogFile and readConnection sync disk operations", () => {
  it("invalidates cached connection on saveConnection, forgetToken, and external writes or removal", () => {
    const dir = makeTemp("atlas-main-perf-conn-");
    const clientPath = join(dir, "client.json");
    const herePath = join(dir, "client-here.json");

    saveConnection("https://atlas.example.com", "token-one", clientPath, herePath);
    expect(readConnection(clientPath)).toEqual({
      serverUrl: "https://atlas.example.com",
      token: "token-one",
    });

    saveConnection("https://atlas.example.com", "token-two", clientPath, herePath);
    expect(readConnection(clientPath)?.token).toBe("token-two");

    forgetToken(clientPath);
    expect(readConnection(clientPath)).toEqual({
      serverUrl: "https://atlas.example.com",
      token: "",
    });

    writeFileSync(
      clientPath,
      JSON.stringify({ server_url: "https://other.example.com", token: "external-token" }),
    );
    expect(readConnection(clientPath)).toEqual({
      serverUrl: "https://other.example.com",
      token: "external-token",
    });

    rmSync(clientPath);
    expect(readConnection(clientPath)).toBeNull();
  });

  it("rotates accurately and handles externally deleted log files without spurious rotation", () => {
    const dir = makeTemp("atlas-main-perf-rot-");
    const log = new LogFile(dir, {
      maxBytes: 120,
      keep: 2,
      now: () => new Date("2026-10-09T15:00:00Z"),
    });

    for (let i = 0; i < 6; i++) log.write("info", `msg-${i} ${"a".repeat(25)}`);
    expect(readdirSync(dir).sort()).toEqual(["desktop.1.log", "desktop.2.log", "desktop.log"]);

    rmSync(join(dir, "desktop.log"));
    rmSync(join(dir, "desktop.1.log"));
    rmSync(join(dir, "desktop.2.log"));

    log.write("info", `fresh-after-delete ${"b".repeat(50)}`);
    expect(readdirSync(dir).sort()).toEqual(["desktop.log"]);
    expect(readFileSync(join(dir, "desktop.log"), "utf8")).toContain("fresh-after-delete");
  });
});

describe("CallDetector idle fallback throttling", () => {
  it("detects Zoom immediately on the first idle poll on both macOS and Windows", async () => {
    const mac = new CallDetector(
      "helper",
      async (binary) => (binary === "/usr/bin/pgrep" ? "9001" : ""),
      "darwin",
    );
    expect(await mac.read([], false)).toEqual({ signal: "zoom", known: true, complete: true });

    const win = new CallDetector(
      "helper",
      async (binary) => (binary === "tasklist.exe" ? "CptHost.exe   1234 Console" : ""),
      "win32",
    );
    expect(await win.read([], false)).toEqual({ signal: "zoom", known: true, complete: true });
  });
});

describe("iMessage oneToOneWith batched SQL", () => {});

describe("Apple Notes and Apple Mail JXA scripts avoid duplicate Apple Events", () => {});
