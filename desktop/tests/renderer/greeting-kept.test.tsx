// R124 (RULINGS-R5-VERDICT, D8): one greeting per part of the day. Chosen when the part begins,
// or at the first Home of the session, and kept until the part changes: leaving Home and coming
// back reads the same line; a new part of the day chooses again.
import { screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { greetingDraw } from "../../src/renderer/store/home-greeted";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  // A Tuesday evening: more than one line is true of it.
  vi.setSystemTime(new Date(2026, 10, 10, 19, 30));
});
afterEach(() => vi.useRealTimers());

it("the same part of the day returns the kept draw; a new part chooses anew", () => {
  let next = 0.1;
  const choose = () => (next += 0.3);
  expect(greetingDraw("evening 2", choose)).toBeCloseTo(0.4);
  expect(greetingDraw("evening 2", choose)).toBeCloseTo(0.4);
  expect(greetingDraw("late 2", choose)).toBeCloseTo(0.7);
});

it("Home says one greeting across ten visits in the same part of the day", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  // The first visit welcomes a new user once (unchanged); from the next, one line.
  await screen.findByRole("heading", { level: 1 });
  const seen = new Set<string | null>();
  for (let i = 0; i < 10; i++) {
    await railTo(user, "Routines");
    await railTo(user, "Home");
    seen.add((await screen.findByRole("heading", { level: 1 })).textContent);
  }
  expect([...seen]).toHaveLength(1);
});
