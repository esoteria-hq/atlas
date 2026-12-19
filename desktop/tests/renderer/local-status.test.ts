// What a connector Atlas reaches without a sign-in says in its Manage panel's head and its Status
// row.
import { describe, expect, it } from "vitest";
import type { Connector } from "../../src/renderer/api/connectors";
import {
  cardStatus,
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
  it("not switched on: the short phrase, never Add an app's sentence", () => {
    expect(localStatus(source("unavailable"), false).words).toBe("Not switched on");
    expect(localStatus(source("unavailable"), false).words).not.toBe(NOT_SWITCHED_ON);
  });

  it.each([
    ["not switched on for this Atlas", source("unavailable"), "Not switched on"],
    ["off", source("off"), "Off"],
    ["feeds waiting for the cloud computer", feeds, WAITS_FOR_THE_CLOUD_COMPUTER],
  ])("%s: the head and the Status row say the same", (_, c, words) => {
    expect(localStatus(c, false)).toEqual({ words, health: "off" });
    expect(localRowStatus(c, false, NOW)).toBe(words);
  });

  it("on: the head says its card's status and the row its last read", () => {
    expect(localStatus(source("on"), false)).toEqual({ words: "Connected", health: "ok" });
    expect(localRowStatus(source("on"), false, NOW)).toBe("Working");
  });
});

const vaultConnector = (
  vault: string | null,
  { connected = true, problem = null }: { connected?: boolean; problem?: string | null } = {},
): Connector => ({
  id: "obsidian",
  name: "Obsidian",
  monogram: "OB",
  shelf: "docs",
  what: "Notes in the vault you choose",
  reads: "the notes in your vault",
  status: connected ? (problem ? "need" : "on") : "off",
  connect: null,
  identity: { account: connected ? vault : null },
  local: { kind: "vault", state: { connected, vault, problem } },
});

describe("Obsidian's vault status", () => {
  it.each([
    ["/notes/Sales", "Sales"],
    ["/notes/Sales/", "Sales"],
    ["/notes/Sales///", "Sales"],
    ["C:\\Users\\pat\\Notes", "Notes"],
    ["C:\\Users\\pat\\Notes\\", "Notes"],
    ["/", "/"],
    ["C:\\", "C:\\"],
  ])("shows %s as %s on its card and in Manage, keeping the full path as title", (path, name) => {
    const c = vaultConnector(path);
    expect(cardStatus(c, { offline: false })).toEqual({
      words: name,
      health: "ok",
      title: path,
    });
    expect(localStatus(c, false)).toEqual({
      words: `Connected · ${name}`,
      health: "ok",
      title: path,
    });
  });

  it("says Can't reach vault when the vault cannot be reached and Off when disconnected", () => {
    expect(localStatus(vaultConnector("/notes/Sales", { problem: "missing" }), false)).toEqual({
      words: "Can't reach vault",
      health: "lost",
    });
    expect(localStatus(vaultConnector("/notes/Sales", { connected: false }), false)).toEqual({
      words: "Off",
      health: "off",
    });
  });
});
