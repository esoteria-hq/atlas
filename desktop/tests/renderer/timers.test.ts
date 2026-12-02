// The renderer's one timer helper: each timer runs on the tests' fake clock and stops when the
// cancel it hands back is called.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { after, every, keyedTimers, oneTimer, sleep } from "../../src/renderer/lib/timers";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("the renderer's timers", () => {
  it("runs a timer when the fake clock passes it, and not once it is cancelled", () => {
    const ran = vi.fn();
    const cancelled = vi.fn();
    after(1_000, ran);
    after(1_000, cancelled)();
    vi.advanceTimersByTime(999);
    expect(ran).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(ran).toHaveBeenCalledTimes(1);
    expect(cancelled).not.toHaveBeenCalled();
  });

  it("repeats until cancelled", () => {
    const ran = vi.fn();
    const stop = every(100, ran);
    vi.advanceTimersByTime(300);
    stop();
    vi.advanceTimersByTime(300);
    expect(ran).toHaveBeenCalledTimes(3);
  });

  it("keeps only the last start of one timer", () => {
    const timer = oneTimer();
    const first = vi.fn();
    const second = vi.fn();
    timer.start(100, first);
    vi.advanceTimersByTime(50);
    timer.start(100, second);
    vi.advanceTimersByTime(100);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("keeps a timer per key, each cancelled on its own or all at once", () => {
    const timers = keyedTimers<string>();
    const a = vi.fn();
    const b = vi.fn();
    const c = vi.fn();
    timers.start("a", 100, a);
    timers.start("b", 100, b);
    timers.cancel("a");
    expect(timers.has("a")).toBe(false);
    vi.advanceTimersByTime(100);
    expect(a).not.toHaveBeenCalled();
    expect(b).toHaveBeenCalledTimes(1);
    expect(timers.has("b")).toBe(false);
    timers.start("c", 100, c);
    timers.cancelAll();
    vi.advanceTimersByTime(100);
    expect(c).not.toHaveBeenCalled();
  });

  it("sleeps until the clock passes, or until its signal aborts", async () => {
    let woke = false;
    void sleep(1_000).then(() => (woke = true));
    await vi.advanceTimersByTimeAsync(1_000);
    expect(woke).toBe(true);

    const stop = new AbortController();
    let stopped = false;
    void sleep(60_000, stop.signal).then(() => (stopped = true));
    stop.abort();
    await vi.advanceTimersByTimeAsync(0);
    expect(stopped).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });
});
