// Coming back online: main hears no event for it, so the network is read on a timer, and each time
// it comes back the device line is checked.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ONLINE_EVERY_MS, watchOnline } from "../../src/main/device/online";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("coming back online", () => {
  it("is told each time the network comes back, never while it stays up or down", () => {
    let online = true;
    const cameBack = vi.fn();
    watchOnline({ isOnline: () => online, cameBack });

    vi.advanceTimersByTime(ONLINE_EVERY_MS * 3);
    expect(cameBack).not.toHaveBeenCalled();

    online = false;
    vi.advanceTimersByTime(ONLINE_EVERY_MS * 3);
    expect(cameBack).not.toHaveBeenCalled();

    online = true;
    vi.advanceTimersByTime(ONLINE_EVERY_MS);
    expect(cameBack).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(ONLINE_EVERY_MS * 3);
    expect(cameBack).toHaveBeenCalledTimes(1);
  });

  it("stops reading once stopped", () => {
    let online = false;
    const cameBack = vi.fn();
    const watch = watchOnline({ isOnline: () => online, cameBack });

    watch.stop();
    online = true;
    vi.advanceTimersByTime(ONLINE_EVERY_MS * 3);
    expect(cameBack).not.toHaveBeenCalled();
  });
});
