// Tests for nightly release channels: SemVer ordering, feed URLs, persistence, and switching.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  compareVersions,
  isDesktopVersion,
  type ReleaseChannel,
} from "../../src/shared/client-version";
import { readUpdateChannel, writeUpdateChannel } from "../../src/main/desktop-state";
import { channelFeedUrl } from "../../src/main/startups";
import { createUpdater, versionLess } from "../../src/main/updater";

describe("nightly release channel", () => {
  it("validates and orders stable and nightly versions by SemVer", () => {
    expect(isDesktopVersion("0.1.12")).toBe(true);
    expect(isDesktopVersion("0.1.13-nightly.1")).toBe(true);
    expect(isDesktopVersion("0.1.13-nightly.20261211.1")).toBe(true);
    expect(isDesktopVersion("0.1.13-canary.1")).toBe(false);
    expect(isDesktopVersion("0.1.13-beta.1")).toBe(false);

    expect(compareVersions("0.1.12", "0.1.13-nightly.1")).toBe(-1);
    expect(compareVersions("0.1.13-nightly.1", "0.1.13-nightly.2")).toBe(-1);
    expect(compareVersions("0.1.13-nightly.2", "0.1.13")).toBe(-1);
    expect(versionLess("0.1.12", "0.1.13-nightly.1")).toBe(true);
    expect(versionLess("0.1.13-nightly.1", "0.1.13")).toBe(true);
    expect(versionLess("0.1.13", "0.1.13-nightly.1")).toBe(false);
  });

  it("rewrites feed URLs between stable and nightly channels", () => {
    expect(channelFeedUrl("https://updates.example.com/stable/darwin/universal/", "nightly")).toBe(
      "https://updates.example.com/nightly/darwin/universal/",
    );
    expect(channelFeedUrl("https://updates.example.com/nightly/linux/x64/", "stable")).toBe(
      "https://updates.example.com/stable/linux/x64/",
    );
    expect(channelFeedUrl("https://updates.example.com/canary/linux/x64/", "nightly")).toBe(
      "https://updates.example.com/nightly/linux/x64/",
    );
  });

  it("persists update channel and migrates legacy canary preference to nightly", () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-channel-"));
    try {
      const path = join(dir, "desktop-state.json");
      expect(readUpdateChannel(path)).toBe("stable");
      writeFileSync(path, JSON.stringify({ update_channel: "canary" }));
      expect(readUpdateChannel(path)).toBe("nightly");
      expect(writeUpdateChannel("nightly", path)).toBe("nightly");
      expect(readUpdateChannel(path)).toBe("nightly");
      expect(writeUpdateChannel("stable", path)).toBe("stable");
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("switches updater channel, persists preference, and accepts nightly targets", async () => {
    const persisted: ReleaseChannel[] = [];
    const seenChecks: ReleaseChannel[] = [];
    let active: ReleaseChannel = "stable";
    const commit = "a".repeat(40);
    const updater = createUpdater({
      current: "0.1.12",
      build: "b".repeat(40),
      builtAt: null,
      channel: {
        current: active,
        onChange: (next) => {
          active = next;
          persisted.push(next);
        },
      },
      driver: {
        check: async () => {
          seenChecks.push(active);
          return active === "nightly"
            ? { version: "0.1.13-nightly.20261211.1", commit, available: true }
            : { version: "0.1.12", commit, available: false };
        },
        download: async () => undefined,
        prepare: async () => undefined,
        install: () => undefined,
      },
      compatibility: async () => null,
      busy: () => false,
      prepare: async () => undefined,
      receipt: { read: () => null, write: () => undefined },
      publish: () => undefined,
    });

    const next = await updater.setChannel("nightly");
    expect(persisted).toEqual(["nightly"]);
    expect(seenChecks).toEqual(["nightly"]);
    expect(next.channel).toBe("nightly");
    expect(next.latest).toBe("0.1.13-nightly.20261211.1");
    expect(next.available).toBe(true);
    expect(next.phase).toBe("ready");
  });
});
