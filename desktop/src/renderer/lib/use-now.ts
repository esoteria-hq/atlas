// The clock for a page that says times relative to now ("in 20 min"). Every caller of one grain
// reads one shared clock, which ticks on the grain's boundary (the whole minute) and on the
// computer's wake, so a window redraws once per tick and its labels never disagree.
import { useSyncExternalStore } from "react";
import { dayKeyOf } from "./time";
import { type Cancel, after } from "./timers";

type Clock = {
  subscribe(changed: () => void): () => void;
  read(): number;
};

const clocks = new Map<number, Clock>();

function clockOf(ms: number): Clock {
  const slot = (t: number) => Math.floor(t / ms);
  const heard = new Set<() => void>();
  let now = Date.now();
  let timer: Cancel | null = null;
  let stopWake: (() => void) | undefined;

  const tell = (t: number) => {
    if (slot(t) !== slot(now)) now = t;
    for (const changed of heard) changed();
  };
  const arm = () => {
    timer?.();
    const armed = slot(Date.now());
    timer = after(ms - (Date.now() % ms), () => {
      const t = Date.now();
      if (slot(t) !== armed) tell(t);
      arm();
    });
  };
  const woke = () => {
    now = Date.now();
    tell(now);
    arm();
  };

  return {
    read() {
      const t = Date.now();
      if (slot(t) !== slot(now)) now = t;
      return now;
    },
    subscribe(changed) {
      heard.add(changed);
      if (heard.size === 1) {
        arm();
        stopWake = window.atlas?.power?.onWake(woke);
      }
      return () => {
        heard.delete(changed);
        if (heard.size) return;
        timer?.();
        timer = null;
        stopWake?.();
        stopWake = undefined;
      };
    },
  };
}

function sharedClock(ms: number): Clock {
  let clock = clocks.get(ms);
  if (!clock) {
    clock = clockOf(ms);
    clocks.set(ms, clock);
  }
  return clock;
}

/** Now, in ms, read again on each whole `ms` and when the computer wakes. */
export function useNow(ms: number): number {
  const clock = sharedClock(ms);
  return useSyncExternalStore(clock.subscribe, clock.read);
}

/** Now as a date, read again on each whole minute and when the computer wakes. */
export function useMinute(): Date {
  return new Date(useNow(60_000));
}

let today = { day: "", start: new Date(0) };

function startOfToday(): Date {
  const day = dayKeyOf(sharedClock(60_000).read());
  if (day !== today.day) today = { day, start: new Date(`${day}T00:00`) };
  return today.start;
}

/** The start of today, one date for every caller, from the minute clock: its caller redraws only
 * when the day turns, so a list grouped by day isn't made again each minute. */
export function useToday(): Date {
  return useSyncExternalStore(sharedClock(60_000).subscribe, startOfToday);
}
