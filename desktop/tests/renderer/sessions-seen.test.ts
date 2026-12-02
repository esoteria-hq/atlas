// What this computer remembers of the sessions the user has seen: kept in localStorage, so a copy
// an older app wrote, or a broken one, starts the count afresh instead of being trusted.
// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { loadSeen, saveSeen } from "../../src/renderer/store/seen";

const KEY = "atlas.sessions.seen";

afterEach(() => localStorage.clear());

it("reads back what it saved", () => {
  saveSeen({ since: 100, at: { acme: 120 } });
  expect(loadSeen()).toEqual({ since: 100, at: { acme: 120 } });
});

it("starts afresh when nothing, or no JSON, was saved", () => {
  expect(loadSeen()).toEqual({ since: null, at: {} });
  localStorage.setItem(KEY, "{not json");
  expect(loadSeen()).toEqual({ since: null, at: {} });
});

it("starts afresh from a saved shape without its sessions", () => {
  for (const saved of [null, 5, "seen", { since: 100 }, { since: 100, at: [120] }]) {
    localStorage.setItem(KEY, JSON.stringify(saved));
    expect(loadSeen()).toEqual({ since: null, at: {} });
  }
});

it("drops a saved time that isn't a number", () => {
  localStorage.setItem(KEY, JSON.stringify({ since: "100", at: { acme: "120", globex: 130 } }));
  expect(loadSeen()).toEqual({ since: null, at: { globex: 130 } });
});
