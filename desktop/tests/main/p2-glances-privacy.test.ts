// P2-C3: Custom Glances blocklist and temporary pause in GlanceWatcher + desktop-state.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  readGlancePrivacy,
  writeGlanceBlocked,
  writeGlancePausedUntil,
} from "../../src/main/desktop-state";
import { isNeverRead, mergedNeverRead } from "../../src/main/glances/never-read";
import { GlanceTally } from "../../src/main/glances/tally";
import { GlanceWatcher } from "../../src/main/glances/watcher";

describe("Glances privacy persistence and watcher enforcement", () => {
  it("persists custom blocked apps/hosts and pause timestamp in desktop-state", () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-glances-privacy-"));
    try {
      const file = join(dir, "desktop-state.json");
      expect(readGlancePrivacy(file)).toEqual({ apps: [], hosts: [], pausedUntil: null });
      writeGlanceBlocked({ apps: ["Signal", " signal "], hosts: ["Docs.Internal"] }, file);
      writeGlancePausedUntil(1_800_000_000_000, file);
      expect(readGlancePrivacy(file)).toEqual({
        apps: ["signal"],
        hosts: ["docs.internal"],
        pausedUntil: 1_800_000_000_000,
      });
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("blocks user-specified apps and domains in mergedNeverRead and isNeverRead", () => {
    const extra = { apps: ["signal"], hosts: ["docs.internal"] };
    const merged = mergedNeverRead(extra);
    expect(merged.apps).toContain("signal");
    expect(merged.hosts).toContain("docs.internal");
    expect(isNeverRead({ app: "Signal", url: undefined }, extra)).toBe(true);
    expect(isNeverRead({ app: "Chrome", url: "https://team.docs.internal/q3" }, extra)).toBe(true);
    expect(isNeverRead({ app: "Chrome", url: "https://example.com" }, extra)).toBe(false);
  });

  it("skips window-text reads while pausedUntil is in the future", async () => {
    const requests: string[] = [];
    const now = 10_000;
    const watcher = new GlanceWatcher({
      helper: {
        request: async (req) => {
          requests.push(req.cmd);
          if (req.cmd === "watch-focus") return { ok: true };
          return { ok: true, app: "Notes", pid: 999, text: "Draft notes" };
        },
      },
      accessibility: async () => true,
      outbox: { put: async () => undefined },
      tally: new GlanceTally(() => undefined),
      ownPid: 1,
      now: () => now,
      newId: () => "g-1",
      platform: "darwin",
      pressing: () => false,
      accounts: () => new Map(),
    });
    watcher.pauseUntil(now + 3_600_000);
    watcher.switched(true);
    await new Promise((r) => setTimeout(r, 20));
    watcher.moved({ event: "click" });
    await new Promise((r) => setTimeout(r, 20));
    expect(requests.filter((c) => c === "window-text")).toEqual([]);
    watcher.switched(false);
  });
});
