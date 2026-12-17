// Every timer the renderer sets, each returning the call that cancels it.
import { useEffect, useState } from "react";

/** Cancels a timer; calling it again, or after the timer ran, does nothing. */
export type Cancel = () => void;

/** Calls `run` once, `ms` from now (0: once this task is done). */
export function after(ms: number, run: () => void): Cancel {
  const id = setTimeout(run, ms);
  return () => clearTimeout(id);
}

export function every(ms: number, run: () => void): Cancel {
  const id = setInterval(run, ms);
  return () => clearInterval(id);
}

export function nextFrame(run: () => void): Cancel {
  const id = requestAnimationFrame(() => run());
  return () => cancelAnimationFrame(id);
}

/** Calls `run` when the window is next idle, or after `latest` ms however busy it is. Null where
 * the window can't tell when it is idle (jsdom), and nothing is set. */
export function whenIdle(latest: number, run: () => void): Cancel | null {
  if (typeof requestIdleCallback !== "function") return null;
  const id = requestIdleCallback(() => run(), { timeout: latest });
  return () => cancelIdleCallback(id);
}

/** Settles `ms` from now, or as soon as `signal` aborts. */
export function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(id);
      signal?.removeEventListener("abort", done);
      resolve();
    };
    const id = setTimeout(done, ms);
    signal?.addEventListener("abort", done, { once: true });
  });
}

/** One timer that starting again replaces: a debounce, a retry, a tick that hides itself. */
export type OneTimer = {
  /** Cancels the timer set before, if any, and calls `run` once, `ms` from now. */
  start(ms: number, run: () => void): void;
  cancel(): void;
  /** Whether it is set and hasn't run. */
  armed(): boolean;
};

export function oneTimer(): OneTimer {
  let cancel: Cancel | null = null;
  return {
    armed: () => cancel !== null,
    start(ms, run) {
      cancel?.();
      cancel = after(ms, () => {
        cancel = null;
        run();
      });
    },
    cancel() {
      cancel?.();
      cancel = null;
    },
  };
}

export type KeyedTimers<K> = {
  start(key: K, ms: number, run: () => void): void;
  cancel(key: K): void;
  has(key: K): boolean;
  cancelAll(): void;
};

export function keyedTimers<K>(): KeyedTimers<K> {
  const set = new Map<K, Cancel>();
  return {
    start(key, ms, run) {
      set.get(key)?.();
      set.set(
        key,
        after(ms, () => {
          set.delete(key);
          run();
        }),
      );
    },
    cancel(key) {
      set.get(key)?.();
      set.delete(key);
    },
    has: (key) => set.has(key),
    cancelAll() {
      for (const cancel of set.values()) cancel();
      set.clear();
    },
  };
}

/** False until `ms` after the caller first draws, then true: a skeleton shown only once a read is slow. */
export function useShownAfter(ms: number): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => after(ms, () => setShown(true)), [ms]);
  return shown;
}

/** False while `active` is false or for the first `ms` after it turns true, then true until it
 * turns false. */
export function useDelayedTrue(active: boolean, ms: number): boolean {
  const [wasActive, setWasActive] = useState(active);
  const [runId, setRunId] = useState(active ? 1 : 0);
  const [shownId, setShownId] = useState(0);
  if (active !== wasActive) {
    setWasActive(active);
    if (active) setRunId((id) => id + 1);
  }
  useEffect(() => {
    if (!active) return;
    return after(ms, () => setShownId(runId));
  }, [active, ms, runId]);
  return active && runId > 0 && shownId === runId;
}

/** A `OneTimer` a component owns: cancelled when it unmounts. */
export function useTimer(): OneTimer {
  const [timer] = useState(oneTimer);
  useEffect(() => timer.cancel, [timer]);
  return timer;
}

/** Counts down whole seconds from `totalSeconds` while `active` is true, calling `onExpire` once
 * when it reaches zero. Resets whenever `active` flips on or `resetKey` changes. */
export function useCountdown(
  active: boolean,
  totalSeconds: number,
  resetKey: number,
  onExpire: () => void,
): number {
  const initial = Math.max(1, Math.ceil(totalSeconds));
  const [remaining, setRemaining] = useState(initial);
  const [prevKey, setPrevKey] = useState(`${active}:${resetKey}:${initial}`);
  const nextKey = `${active}:${resetKey}:${initial}`;
  if (nextKey !== prevKey) {
    setPrevKey(nextKey);
    if (active) setRemaining(initial);
  }
  useEffect(() => {
    if (!active) return;
    let left = initial;
    let expired = false;
    const stop = every(1000, () => {
      left -= 1;
      setRemaining(Math.max(0, left));
      if (left <= 0 && !expired) {
        expired = true;
        stop();
        onExpire();
      }
    });
    return stop;
  }, [active, initial, resetKey, onExpire]);
  return remaining;
}
