// What a connector Atlas reaches without a sign-in says in its Manage panel's head and in its
// Status row: the same words when it waits for the cloud computer, is off or isn't switched on for
// this Atlas, and otherwise its card's status in the head and its last read in the row.
import { describe, expect, it } from "vitest";
import type { Connector } from "../../src/renderer/api/connectors";
import {
  localRowStatus,
  localStatus,
  NOT_SWITCHED_ON,
  WAITS_FOR_THE_CLOUD_COMPUTER,
} from "../../src/renderer/app/connectors/connector-words";

const NOW = new Date("2026-11-26T12:00:00Z");

const source = (status: Connector["status"]): Connector => ({
  id: "hacker_news",
  name: "Hacker News",
  monogram: "HN",
  shelf: "research",
  what: "Public stories and comments.",
  reads: "what Hacker News makes public",
  status,
  connect: null,
  local: {
    kind: "public",
    source: {
      id: "hacker_news",
      name: "Hacker News",
      enabled: status === "on",
      available: status !== "unavailable",
      description: "Public stories and comments.",
      problem: null,
    },
  },
});

const feeds: Connector = {
  id: "public_feeds",
  name: "RSS and Atom feeds",
  monogram: "RS",
  shelf: "research",
  what: "Public feeds you add.",
  reads: "the feeds you add",
  status: "off",
  connect: null,
  local: { kind: "feeds", read: { feeds: [], available: false, notice: "" } },
};

describe("a local connector's status in its Manage panel", () => {
  // A head is a short phrase, as "Reading" and "Off" are; Add an app and the consent sheet keep the
  // sentence (`NOT_SWITCHED_ON`).
  it("not switched on: the short phrase, never Add an app's sentence", () => {
    expect(localStatus(source("unavailable"), false).words).toBe("Not switched on");
    expect(localStatus(source("unavailable"), false).words).not.toBe(NOT_SWITCHED_ON);
  });

  it.each([
    ["not switched on for this Atlas", source("unavailable"), "Not switched on"],
    ["off", source("off"), "Off"],
    ["feeds waiting for the cloud computer", feeds, WAITS_FOR_THE_CLOUD_COMPUTER],
  ])("%s: the head and the Status row say the same", (_, c, words) => {
    expect(localStatus(c, false)).toEqual({ words, lost: false });
    expect(localRowStatus(c, false, NOW)).toBe(words);
  });

  it("on: the head says its card's status and the row its last read", () => {
    expect(localStatus(source("on"), false)).toEqual({ words: "Reading", lost: false });
    expect(localRowStatus(source("on"), false, NOW)).toBe("Working");
  });
});
