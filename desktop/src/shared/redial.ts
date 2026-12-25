// How long a line to Atlas waits before it dials again: one rule for every line.

/** Why a line is to dial again: a try that failed, an open line the engine closed (a restart or
 * deploy), or the network back. */
export type Redial = "failed" | "closed" | "network-returned";

/** Close codes an engine gives an open line it means to close: normal, going away (shutting
 * down) and service restart. Any other close is the network's, or a refusal of the line's own. */
export const CLOSED_BY_THE_ENGINE: ReadonlySet<number> = new Set([1000, 1001, 1012]);

/** The first wait after a failed try, and the most any later one waits. */
export const FIRST_WAIT_MS = 1_000;
export const LONGEST_WAIT_MS = 60_000;
/** The most a dial waits once the network returns. */
export const NETWORK_BACK_MS = 250;

/** The wait before the next dial; `random` is in [0, 1). After `failures` failed tries in a row
 * (1 for the first): FIRST_WAIT_MS, twice as long after each failure, never past LONGEST_WAIT_MS;
 * with `spread`, less up to half of it at random. After the engine closed an open line: 0.5 to 3 s
 * at random. When the network returns: up to NETWORK_BACK_MS. */
export function redialWait(
  why: Redial,
  failures: number,
  random: () => number,
  { spread = false }: { spread?: boolean } = {},
): number {
  switch (why) {
    case "failed": {
      const wait = doublingWait({ failures, firstMs: FIRST_WAIT_MS, longestMs: LONGEST_WAIT_MS });
      return spread ? wait - (wait / 2) * random() : wait;
    }
    case "closed":
      return 500 + random() * 2_500;
    case "network-returned":
      return random() * NETWORK_BACK_MS;
    default: {
      const _exhaustive: never = why;
      return _exhaustive;
    }
  }
}

/** One dial waiting at a time, failure waits spread so the lines of many computers dropped
 * together don't all dial back at once. */
export interface LineRedials {
  /** Dial now; a dial that throws is logged and counts as a failure. */
  dial(): void;
  /** Dial again after the wait for `why`. After a failure or the engine's close, a dial already
   * waiting stands; the network back goes in its place without resetting failures until the line
   * is good again. */
  after(why: Redial): void;
  /** The line is good again (open, or ready): the next failure waits the first wait. */
  good(): void;
  /** The line is stopped for good: nothing waiting dials, and nothing dials again. */
  stop(): void;
}

export function lineRedials({
  line,
  dial,
  random = Math.random,
}: {
  line: string;
  dial: () => void;
  random?: (() => number) | undefined;
}): LineRedials {
  let failures = 0;
  let waiting: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  const redials: LineRedials = {
    dial: () => {
      waiting = undefined;
      if (stopped) return;
      try {
        dial();
      } catch (error) {
        console.warn(`[${line}] couldn't dial: ${String(error)}`);
        redials.after("failed");
      }
    },
    after: (why) => {
      if (stopped) return;
      if (why === "network-returned") {
        clearTimeout(waiting);
        waiting = undefined;
      }
      if (waiting) return;
      if (why === "failed") failures += 1;
      else if (why === "closed") failures = 0;
      waiting = setTimeout(redials.dial, redialWait(why, failures, random, { spread: true }));
    },
    good: () => {
      failures = 0;
    },
    stop: () => {
      stopped = true;
      clearTimeout(waiting);
      waiting = undefined;
    },
  };
  return redials;
}

/** The wait after `failures` tries in a row that failed (1 for the first): `firstMs`, then twice
 * as long after each failure, never past `longestMs`. */
export function doublingWait({
  failures,
  firstMs,
  longestMs,
}: {
  failures: number;
  firstMs: number;
  longestMs: number;
}): number {
  return Math.min(firstMs * 2 ** Math.max(0, failures - 1), longestMs);
}
