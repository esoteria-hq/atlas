// The desktop's own log on this computer: every line kept, rotated by size, never more files than
// it keeps.
import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LogFile } from "../../src/main/log-file";

const folder = () => mkdtempSync(join(tmpdir(), "atlas-log-"));

describe("the desktop's log file", () => {
  it("writes each line with its time and level", () => {
    const dir = folder();
    const log = new LogFile(dir, {
      maxBytes: 1_000,
      keep: 2,
      now: () => new Date("2026-10-09T15:00:00Z"),
    });

    log.write("warn", "[keys] helper not armed");

    expect(readFileSync(join(dir, "desktop.log"), "utf8")).toBe(
      "2026-10-09T15:00:00.000Z warn [keys] helper not armed\n",
    );
  });

  it("rotates once a file is full and keeps only as many as it should", () => {
    const dir = folder();
    const log = new LogFile(dir, {
      maxBytes: 100,
      keep: 2,
      now: () => new Date("2026-10-09T15:00:00Z"),
    });

    for (let line = 0; line < 20; line++) log.write("info", `line ${line} ${"x".repeat(30)}`);

    expect(readdirSync(dir).sort()).toEqual(["desktop.1.log", "desktop.2.log", "desktop.log"]);
    const newest = readFileSync(join(dir, "desktop.log"), "utf8");
    expect(newest).toContain("line 19");
    expect(newest.length).toBeLessThanOrEqual(100);
  });
});

// The log belongs to whoever is signed in: signing out empties it, so the next user's Send logs to
// Esoteria never carries the last one's lines to their server.
describe("the log emptied at sign-out", () => {
  it("keeps none of what was written before, and goes on writing after", () => {
    const dir = folder();
    writeFileSync(join(dir, "notes.txt"), "not the log\n");
    const log = new LogFile(dir, { maxBytes: 100, keep: 2, now: () => new Date(0) });
    for (let line = 0; line < 10; line++)
      log.write("info", `Dana's line ${line} ${"x".repeat(30)}`);

    log.clear();
    log.write("info", "Priya signed in");

    expect(readdirSync(dir).sort()).toEqual(["desktop.log", "notes.txt"]);
    expect(readFileSync(join(dir, "desktop.log"), "utf8")).toBe(
      "1970-01-01T00:00:00.000Z info Priya signed in\n",
    );
  });
});

describe("an error the log writes", () => {
  it("is told to whoever listens, a warning is not", () => {
    const log = new LogFile(folder(), { maxBytes: 1_000, keep: 1, now: () => new Date(0) });
    const told: string[] = [];
    log.onError((text) => told.push(text));

    log.write("warn", "slow helper");
    log.write("error", "the helper exited");

    expect(told).toEqual(["the helper exited"]);
  });
});

describe("private diagnostics", () => {
  it.each([
    ['password="private words"; Acme renews in March.', "private words"],
    ['OPENAI_API_KEY="private-provider-key"; Acme renews in March.', "private-provider-key"],
    ["Authorization: Basic cHJpdmF0ZTpwYWly; Acme renews in March.", "cHJpdmF0ZTpwYWly"],
    ["Authorization: Bearer private-bearer-value; Acme renews in March.", "private-bearer-value"],
    ['{"refresh_token":"private-refresh-value","company":"Acme"}', "private-refresh-value"],
    [
      "https://rep:private-url-password@example.com/?code=private-code&company=Acme",
      "private-url-password",
    ],
  ])("scrubs credentials before writing or notifying (case %#)", (text, credential) => {
    const dir = folder();
    const log = new LogFile(dir);
    const told: string[] = [];
    log.onError((line) => told.push(line));

    log.write("error", text);

    const retained = readFileSync(join(dir, "desktop.log"), "utf8");
    expect(retained).not.toContain(credential);
    expect(told[0]).not.toContain(credential);
    expect(retained).toContain("Acme");
    expect(told[0]).toContain("Acme");
    expect(retained).not.toContain("private-code");
    expect(told[0]).not.toContain("private-code");
  });

  it("scrubs this computer's current token even when it is unlabeled or encoded", () => {
    const dir = folder();
    let token = "private-atlas-key-one";
    const log = new LogFile(dir, { secrets: () => [token] });
    const told: string[] = [];
    log.onError((line) => told.push(line));
    log.write("error", `Acme: ${token}, ${Buffer.from(token).toString("base64")}`);
    token = "private-atlas-key-two";
    log.write("error", `Acme: ${token}`);

    const retained = readFileSync(join(dir, "desktop.log"), "utf8");
    expect(retained).not.toContain("private-atlas-key");
    expect(retained).not.toContain(Buffer.from("private-atlas-key-one").toString("base64"));
    expect(told.join("\n")).not.toContain("private-atlas-key");
    expect(told.every((line) => line.includes("Acme"))).toBe(true);
  });
});
