// How long a line to Atlas waits before it dials again: one rule for every line, the chat socket
// (chat-socket.ts, engine-client.ts), the device line (main/device/line.ts) and the traffic line
// (main/mac-route/line.ts), taken from Grok Bot's for its transcript stream
// (.scratch/state-machines/issues/13-chat-connection.md); and the redials of a line main keeps in
// the background (`lineRedials`), which spread their failure waits. The helper's restarts
// (main/helper/client.ts) double the same way (`doublingWait`).

/** Why a line is to dial again: a try that failed (a dial that didn't open, a line lost or gone
 * silent), an open line the engine closed (a restart or deploy), or the network back (the
 * computer woke or came back online, or Atlas answered again). */
export type Redial = "failed" | "closed" | "network-returned";

/** Close codes an engine gives an open line it means to close: normal, going away (shutting
 * down) and service restart. Any other close is the network's, or a refusal of the line's own. */
export const CLOSED_BY_THE_ENGINE: ReadonlySet<number> = new Set([1000, 1001, 1012]);

/** The wait before the next dial; `random` is in [0, 1). After `failures` failed tries in a row
 * (1 for the first): 1 s, twice as long after each failure, never past 60 s; with `spread`, less
 * up to half of it at random. After the engine closed an open line: 0.5 to 3 s at random. When
 * the network returns: up to 250 ms. */
export function redialWait(
  why: Redial,
  failures: number,
  random: () => number,
  { spread = false }: { spread?: boolean } = {},
): number {
  switch (why) {
    case "failed": {
      const wait = doublingWait({ failures, firstMs: 1_000, longestMs: 60_000 });
      return spread ? wait - (wait / 2) * random() : wait;
    }
    case "closed":
      return 500 + random() * 2_500;
    case "network-returned":
      return random() * 250;
    default: {
      const _exhaustive: never = why;
      return _exhaustive;
    }
  }
}

/** The redials of a line main keeps in the background (the device line, the traffic line): one
 * dial waiting at a time, on `redialWait` with its failure waits spread, so the lines of many
 * computers dropped together (a gateway or engine restart) don't all dial back at once. */
export interface LineRedials {
  /** Dial now. A dial that throws (a server address the socket refuses, client.json edited by
   * hand) is logged as the line's and counts as a failure: the line dials again later. */
  dial(): void;
  /** Dial again after the wait for `why`. After a failure or the engine's close, a dial already
   * waiting stands; the network back forgets the failures and goes in its place. */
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
  /** The line's name in the log. */
  line: string;
  dial: () => void;
  /** A number in [0, 1) that spreads the redials; Math.random unless a test fixes it. */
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
      failures = why === "failed" ? failures + 1 : 0;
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
