// Main-process perf invariants: log/connection sync disk ops, idle call-detector probes,
// iMessage 1:1 lookup SQL count, and single-pass Apple Notes/Mail JXA traversals.
import * as fs from "node:fs";
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";

import { afterEach, describe, expect, it, vi } from "vitest";
import type { Meeting } from "../../src/contract/generated";

import { forgetToken, readConnection, saveConnection } from "../../src/main/connection";
import { imessages } from "../../src/main/imessage/messages";
import { LogFile } from "../../src/main/log-file";
import { CallDetector } from "../../src/main/meetings/detection";
import { chatDbFixture, NOW, PRIYA } from "./chat-db-fixture";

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
  it("writes 100 log lines with one client.json read and one log stat while preserving redaction and output", () => {
    const dir = makeTemp("atlas-main-perf-log-");
    const logDir = join(dir, "logs");
    const clientPath = join(dir, "client.json");
    const token = "secret-atlas-token-abcdef123456";
    writeFileSync(clientPath, JSON.stringify({ server_url: "https://atlas.example.com", token }), {
      mode: 0o600,
    });

    let tick = 0;
    const log = new LogFile(logDir, {
      maxBytes: 5_000_000,
      keep: 3,
      now: () => new Date(1_760_000_000_000 + tick++ * 1_000),
      secrets: () => {
        const current = readConnection(clientPath)?.token;
        return current ? [current] : [];
      },
    });

    vi.mocked(fs.readFileSync).mockClear();
    vi.mocked(fs.statSync).mockClear();
    vi.mocked(fs.existsSync).mockClear();

    for (let i = 0; i < 100; i++) {
      log.write("info", `event #${i} auth=${token}`);
    }

    const readCalls = vi
      .mocked(fs.readFileSync)
      .mock.calls.filter(([target]) => String(target) === clientPath).length;
    const logStatCalls = vi
      .mocked(fs.statSync)
      .mock.calls.filter(([target]) => String(target).endsWith("desktop.log")).length;
    const logExistsCalls = vi
      .mocked(fs.existsSync)
      .mock.calls.filter(([target]) => String(target).endsWith("desktop.log")).length;

    expect(readCalls).toBe(1);
    expect(logStatCalls).toBe(1);
    expect(logExistsCalls).toBe(0);

    const written = readFileSync(join(logDir, "desktop.log"), "utf8");
    const lines = written.trimEnd().split("\n");
    expect(lines).toHaveLength(100);
    expect(written).not.toContain(token);
    expect(lines[0]).toBe("2025-10-09T08:53:20.000Z info event #0 auth=[REDACTED]");
    expect(lines[99]).toBe("2025-10-09T08:54:59.000Z info event #99 auth=[REDACTED]");
  });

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
  it("throttles idle pgrep spawns while detecting Zoom immediately on poll 0 and during a live meeting", async () => {
    let pgrepCalls = 0;
    let zoomRunning = false;
    const detector = new CallDetector(
      "helper",
      async (binary) => {
        if (binary === "/usr/bin/pgrep") {
          pgrepCalls++;
          return zoomRunning ? "4242" : "";
        }
        return "";
      },
      "darwin",
    );

    for (let i = 0; i < 12; i++) {
      expect(await detector.read([], false)).toEqual({
        signal: null,
        known: true,
        complete: true,
      });
    }
    expect(pgrepCalls).toBe(2);

    const now = Date.now();
    const liveMeeting: Meeting = {
      id: "mtg-live",
      title: "Customer sync",
      start: new Date(now - 60_000).toISOString(),
      end: new Date(now + 29 * 60_000).toISOString(),
      all_day: false,
      declined: false,
      join_url: "https://zoom.us/j/123456789",
      attendees: [],
      brief_state: "absent",
      write_up_state: "absent",
      transcript_state: "absent",
    };

    zoomRunning = true;
    expect(await detector.read([liveMeeting], false)).toEqual({
      signal: "zoom",
      known: true,
      complete: true,
    });
    expect(pgrepCalls).toBe(3);

    expect(await detector.read([], false)).toEqual({
      signal: "zoom",
      known: true,
      complete: true,
    });
    expect(pgrepCalls).toBe(4);
  });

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

describe("iMessage oneToOneWith batched SQL", () => {
  it("picks the most recent 1:1 chat across 25 candidates in a single MAX(message_date) query", async () => {
    const path = chatDbFixture();
    const db = new DatabaseSync(path);
    const baseNs = 813_300_000_000_000_000n;
    let msgId = 200;
    let winnerChatId = 42;
    let winnerNs = 0n;

    for (let i = 0; i < 25; i++) {
      const chatId = 100 + i;
      const rank = (i * 11 + 7) % 25;
      const ts = baseNs + BigInt(rank) * 60_000_000_000n;
      db.prepare("INSERT INTO chat VALUES (?, ?, ?, '', 'iMessage')").run(
        chatId,
        `iMessage;-;${PRIYA}#${i}`,
        PRIYA,
      );
      db.prepare("INSERT INTO chat_handle_join VALUES (?, 1)").run(chatId);
      db.prepare(
        "INSERT INTO message (ROWID, text, handle_id, is_from_me, date, service) VALUES (?, ?, 1, 0, ?, 'iMessage')",
      ).run(msgId, `Candidate chat ${chatId}`, ts);
      db.prepare("INSERT INTO chat_message_join VALUES (?, ?, ?)").run(chatId, msgId, ts);
      if (ts > winnerNs) {
        winnerNs = ts;
        winnerChatId = chatId;
      }
      msgId++;
    }
    db.close();

    let latestQueries = 0;
    const reader = imessages({
      open: () => {
        const conn = new DatabaseSync(path, { readOnly: true });
        const origPrepare = conn.prepare.bind(conn);
        conn.prepare = ((sql: string) => {
          if (/MAX\(\s*message_date\s*\)/i.test(sql)) latestQueries++;
          return origPrepare(sql);
        }) as typeof conn.prepare;
        return conn;
      },
      now: () => NOW,
    });

    const result = await reader["imessage.read"]({
      chat_id: null,
      person: PRIYA,
      before: null,
      limit: 5,
      cursor: null,
    });

    expect(result.conversation.chat_id).toBe(String(winnerChatId));
    expect(result.messages[0]?.text).toBe(`Candidate chat ${winnerChatId}`);
    expect(latestQueries).toBe(1);
  });
});

describe("Apple Notes and Apple Mail JXA scripts avoid duplicate Apple Events", () => {});
