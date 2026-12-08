// How launches went on this computer, kept in ~/.atlas.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { feedBase, installerLink, startups } from "../../src/main/startups";

const COMMIT = "0123456789ab".padEnd(40, "c");
const home = () => mkdtempSync(join(tmpdir(), "atlas-startups-"));
const build = (version: string) => ({ version, commit: COMMIT });

describe("how launches went", () => {
  it("is nothing until a launch is kept, then reads back", () => {
    const kept = startups(home());
    expect(kept.read()).toEqual({ lastStarted: null, couldNotStart: null });
    kept.started(build("0.1.4"));
    kept.couldNotStart(build("0.1.5"));
    expect(kept.read()).toEqual({ lastStarted: build("0.1.4"), couldNotStart: build("0.1.5") });
  });

  it("forgets that a version couldn't start once it starts", () => {
    const kept = startups(home());
    kept.couldNotStart(build("0.1.5"));
    kept.started(build("0.1.4"));
    expect(kept.read().couldNotStart).toEqual(build("0.1.5"));
    kept.started(build("0.1.5"));
    expect(kept.read()).toEqual({ lastStarted: build("0.1.5"), couldNotStart: null });
  });

  it("is nothing when what is kept isn't one", () => {
    const folder = home();
    for (const text of ["not json", "[]", '{"lastStarted":{"version":"0.1.4"}}']) {
      writeFileSync(join(folder, "startups.json"), text);
      expect(startups(folder).read()).toEqual({ lastStarted: null, couldNotStart: null });
    }
  });
});

describe("where an installer is published", () => {
  const yml =
    "provider: generic\nurl: https://downloads.example.com/atlas/stable/darwin/universal/\n";

  it("reads the feed's base from the package's update settings", () => {
    expect(feedBase(yml)).toBe("https://downloads.example.com/atlas/stable/darwin/universal/");
    expect(feedBase("provider: generic\nurl: 'https://x.example/a/stable/win32/x64'\n")).toBe(
      "https://x.example/a/stable/win32/x64/",
    );
    expect(feedBase("provider: generic\nurl: http://insecure.example/\n")).toBeNull();
    expect(feedBase("")).toBeNull();
  });

  it("names each version's installer as the release publishes it", () => {
    const feed = feedBase(yml);
    expect(installerLink({ build: build("0.1.3"), feed, platform: "darwin", arch: "arm64" })).toBe(
      "https://downloads.example.com/atlas/stable/darwin/universal/Atlas-0.1.3-0123456789ab-darwin-universal.dmg",
    );
    expect(
      installerLink({
        build: build("0.1.3"),
        feed: "https://x.example/a/stable/win32/x64/",
        platform: "win32",
        arch: "x64",
      }),
    ).toBe("https://x.example/a/stable/win32/x64/Atlas-0.1.3-win32-x64.exe");
    expect(
      installerLink({ build: build("0.1.3"), feed: null, platform: "darwin", arch: "arm64" }),
    ).toBeNull();
    expect(
      installerLink({
        build: build("0.1.3"),
        feed: "https://x.example/a/stable/linux/x64/",
        platform: "linux",
        arch: "x64",
      }),
    ).toBe("https://x.example/a/stable/linux/x64/Atlas-0.1.3-linux-x64.AppImage");
    expect(
      installerLink({ build: build("0.1.3"), feed, platform: "freebsd", arch: "x64" }),
    ).toBeNull();
  });
});
