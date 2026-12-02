// The line under a device on Settings › Account: when it was last seen.
import { expect, it } from "vitest";
import { seenWords } from "../../src/renderer/app/settings/AccountTab";

const now = new Date(2026, 9, 20, 14, 33);
const seen = (minutes: number) => new Date(now.getTime() - minutes * 60_000).toISOString();

it("the device showing the page is in use, however long ago the engine last noted it", () => {
  expect(seenWords({ id: "mac", name: "Mac", lastSeen: seen(21), here: true }, now)).toBe(
    "In use now",
  );
});

it("another device is in use only when it checked in lately", () => {
  expect(seenWords({ id: "pc", name: "PC", lastSeen: seen(5), here: false }, now)).toBe(
    "In use now",
  );
  expect(seenWords({ id: "pc", name: "PC", lastSeen: seen(21), here: false }, now)).toMatch(
    /^Last seen today/,
  );
});
