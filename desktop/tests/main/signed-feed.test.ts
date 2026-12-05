// A Linux AppImage takes its update feed only with Esoteria's signature beside it: a feed changed
// after it was signed, one with no signature, or one signed by a key the app doesn't carry gives
// electron-updater nothing to update to.
import { generateKeyPairSync, sign, type KeyObject } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { AppUpdater } from "electron-updater";
import { describe, expect, it } from "vitest";
import { feedIsSigned, RELEASE_KEYS, SignedFeed, updateKeys } from "../../src/main/signed-feed";

const FEED = `version: 0.1.11
files:
  - url: Atlas-0.1.11-b732a9b85756-linux-x64.AppImage
    sha512: ${"A".repeat(86)}==
    size: 120000000
path: Atlas-0.1.11-b732a9b85756-linux-x64.AppImage
sha512: ${"A".repeat(86)}==
releaseName: ${"b".repeat(40)}
releaseDate: '2026-12-04T00:00:00.000Z'
`;

const pair = () => generateKeyPairSync("ed25519");
const release = pair();
const signatureOf = (text: string, key: KeyObject = release.privateKey) =>
  sign(null, Buffer.from(text), key).toString("base64") + "\n";
const pem = (key: KeyObject) => key.export({ type: "spki", format: "pem" }).toString();

describe("whether a feed is signed", () => {
  it("is when a key the app carries verifies the feed's own bytes", () => {
    expect(feedIsSigned(FEED, signatureOf(FEED), [release.publicKey])).toBe(true);
  });

  it.each([
    ["changed after it was signed", FEED.replace("0.1.11", "0.1.12"), signatureOf(FEED)],
    ["signed by another key", FEED, signatureOf(FEED, pair().privateKey)],
    ["with no signature", FEED, null],
    ["with a signature that isn't one", FEED, "not a signature\n"],
  ])("isn't %s", (_case, feed, signature) => {
    expect(feedIsSigned(feed, signature, [release.publicKey])).toBe(false);
  });

  it("isn't when the app carries no key at all", () => {
    expect(feedIsSigned(FEED, signatureOf(FEED), [])).toBe(false);
  });

  it("is by any key the app carries, so a new key can join before it signs", () => {
    const next = pair();
    const keys = updateKeys(`# The keys.\n${pem(release.publicKey)}${pem(next.publicKey)}`);
    expect(feedIsSigned(FEED, signatureOf(FEED, next.privateKey), keys)).toBe(true);
  });
});

describe("the key file", () => {
  it("is the app's own keys, Ed25519 each", () => {
    const file = readFileSync(
      join(import.meta.dirname, "../../build/linux-update-keys.pem"),
      "utf8",
    );
    expect(RELEASE_KEYS.map((key) => key.export({ type: "spki", format: "der" }))).toEqual(
      updateKeys(file).map((key) => key.export({ type: "spki", format: "der" })),
    );
    expect(RELEASE_KEYS.every((key) => key.asymmetricKeyType === "ed25519")).toBe(true);
  });

  it("refuses a key that isn't Ed25519", () => {
    const rsa = generateKeyPairSync("rsa", { modulusLength: 1024 });
    expect(() => updateKeys(pem(rsa.publicKey))).toThrow("Ed25519");
  });
});

/** A feed site: each path's text, or a 404 for a path it doesn't have. */
function site(files: Record<string, string>) {
  const asked: string[] = [];
  const executor = {
    request: async (options: { path?: string | null }) => {
      const path = options.path ?? "";
      asked.push(path);
      const text = files[path];
      if (text === undefined) throw Object.assign(new Error("Not Found"), { statusCode: 404 });
      return text;
    },
  };
  const updater = { channel: null, isAddNoCacheQuery: false } as unknown as AppUpdater;
  const feed = (keys: readonly KeyObject[]) =>
    new SignedFeed(
      { provider: "custom", url: "https://downloads.example/atlas/stable/linux/x64/", keys },
      updater,
      { executor, platform: "linux", isUseMultipleRangeRequest: true } as never,
    );
  return { asked, feed };
}

const FEED_PATH = `/atlas/stable/linux/x64/latest-linux${process.arch === "x64" ? "" : `-${process.arch}`}.yml`;

describe("the feed an AppImage updates from", () => {
  it("reads the feed and its signature beside it, and gives electron-updater the release", async () => {
    const { asked, feed } = site({ [FEED_PATH]: FEED, [`${FEED_PATH}.sig`]: signatureOf(FEED) });

    const info = await feed([release.publicKey]).getLatestVersion();

    expect(info.version).toBe("0.1.11");
    expect(asked).toEqual([FEED_PATH, `${FEED_PATH}.sig`]);
  });

  it.each([
    ["a feed changed after it was signed", FEED.replace("0.1.11", "0.1.12"), signatureOf(FEED)],
    ["a feed with no signature", FEED, undefined],
    ["a feed signed by another key", FEED, signatureOf(FEED, pair().privateKey)],
  ])("gives nothing for %s", async (_case, text, signature) => {
    const files: Record<string, string> = { [FEED_PATH]: text };
    if (signature !== undefined) files[`${FEED_PATH}.sig`] = signature;

    await expect(site(files).feed([release.publicKey]).getLatestVersion()).rejects.toThrow(
      "signature",
    );
  });

  it("refuses to be made without the keys to check with", () => {
    expect(() => site({}).feed(undefined as never)).toThrow("keys");
  });
});
