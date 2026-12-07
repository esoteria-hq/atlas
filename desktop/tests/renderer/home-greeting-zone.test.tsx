// Home's greeting on the user's own clock, not this computer's.
import { screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const HONOLULU = async () => ({ name: "Pacific/Honolulu", from: null });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  // 8:00 pm on Sunday in Honolulu, while this computer's UTC clock says Monday morning.
  vi.setSystemTime(new Date("2026-12-07T06:00:00Z"));
});
afterEach(() => vi.useRealTimers());

it("greets the user's Sunday evening, not this computer's Monday morning", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
  await openMainWindow({ engine, sources: { timeZone: HONOLULU } });
  const greeting = await screen.findByRole("heading", { level: 1, name: /\S/ });
  expect(greeting.textContent).toMatch(/^(Good evening|Happy Sunday)\b/);
});
