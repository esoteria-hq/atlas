// Tests for canary release channels: SemVer ordering, feed URLs, persistence, and switching.
import { mkdtempSync, rmSync } from "node:fs";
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

describe("canary release channel", () => {
  it("validates and orders stable and canary versions by SemVer", () => {
    expect(isDesktopVersion("0.1.12")).toBe(true);
    expect(isDesktopVersion("0.1.13-canary.1")).toBe(true);
    expect(isDesktopVersion("0.1.13-canary.20261209.1")).toBe(true);
    expect(isDesktopVersion("0.1.13-beta.1")).toBe(false);

    expect(compareVersions("0.1.12", "0.1.13-canary.1")).toBe(-1);
    expect(compareVersions("0.1.13-canary.1", "0.1.13-canary.2")).toBe(-1);
    expect(compareVersions("0.1.13-canary.2", "0.1.13")).toBe(-1);
    expect(versionLess("0.1.12", "0.1.13-canary.1")).toBe(true);
    expect(versionLess("0.1.13-canary.1", "0.1.13")).toBe(true);
    expect(versionLess("0.1.13", "0.1.13-canary.1")).toBe(false);
  });

  it("rewrites feed URLs between stable and canary channels", () => {
    expect(channelFeedUrl("https://updates.example.com/stable/darwin/universal/", "canary")).toBe(
      "https://updates.example.com/canary/darwin/universal/",
    );
    expect(channelFeedUrl("https://updates.example.com/canary/linux/x64/", "stable")).toBe(
      "https://updates.example.com/stable/linux/x64/",
    );
  });

  it("persists update channel in desktop-state.json", () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-channel-"));
    try {
      const path = join(dir, "desktop-state.json");
      expect(readUpdateChannel(path)).toBe("stable");
      expect(writeUpdateChannel("canary", path)).toBe("canary");
      expect(readUpdateChannel(path)).toBe("canary");
      expect(writeUpdateChannel("stable", path)).toBe("stable");
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("switches updater channel, persists preference, and accepts canary targets", async () => {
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
          return active === "canary"
            ? { version: "0.1.13-canary.1", commit, available: true }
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

    const next = await updater.setChannel("canary");
    expect(persisted).toEqual(["canary"]);
    expect(seenChecks).toEqual(["canary"]);
    expect(next.channel).toBe("canary");
    expect(next.latest).toBe("0.1.13-canary.1");
    expect(next.available).toBe(true);
    expect(next.phase).toBe("ready");
  });
});
