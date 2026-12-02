// A file whose tests seed work "minutes ago" and read it back as today's (Home's Today, a routine's
// runs, a result's row) fails in the first minutes after this computer's midnight, when that work
// falls on yesterday: CI ran #327's shard 1 from 23:57 to 00:02 UTC and lost eight such tests. Its
// tests run at today's midday instead, the clock still moving as a real one does. Only Date is
// faked, so timers, waits and animation frames are untouched.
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
