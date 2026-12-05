// Runs a file's tests at today's midday, so work seeded "minutes ago" never falls on yesterday.
import { afterEach, beforeEach, vi } from "vitest";

/** Runs every test of the calling file at 12:00 today, local time, with the clock running. */
export function atMidday(): void {
  beforeEach(() => {
    const midday = new Date();
    midday.setHours(12, 0, 0, 0);
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(midday);
  });
  afterEach(() => {
    vi.useRealTimers();
  });
}
