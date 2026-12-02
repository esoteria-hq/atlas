// Every timer the renderer sets, and the one place it sets them (lint refuses a raw setTimeout,
// setInterval, requestAnimationFrame or requestIdleCallback elsewhere). Each returns the call
// that cancels it, which an effect returns as its cleanup, so nothing outlives what started it;
// each reads the browser's timer when it runs, so vitest's fake clock drives it in a test.
import { useEffect, useState } from "react";

/** Cancels a timer; calling it again, or after the timer ran, does nothing. */
export type Cancel = () => void;

/** Calls `run` once, `ms` from now (0: once this task is done). */
export function after(ms: number, run: () => void): Cancel {
  const id = setTimeout(run, ms);
  return () => clearTimeout(id);
}

/** Calls `run` every `ms` until cancelled. */
export function every(ms: number, run: () => void): Cancel {
  const id = setInterval(run, ms);
  return () => clearInterval(id);
}

/** Calls `run` before the window paints its next frame. */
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

/** A `OneTimer` per key: a store's wait per card, draft or toast. */
export type KeyedTimers<K> = {
  start(key: K, ms: number, run: () => void): void;
  cancel(key: K): void;
  /** Whether `key`'s timer is set and hasn't run. */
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

/** A `OneTimer` a component owns: cancelled when it unmounts. */
export function useTimer(): OneTimer {
  const [timer] = useState(oneTimer);
  useEffect(() => timer.cancel, [timer]);
  return timer;
}
