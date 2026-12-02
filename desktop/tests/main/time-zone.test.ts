// The zone this computer's clock is in, read fresh each time (a long-running app's own Intl keeps
// the zone it started in), and the watch that tells the engine only when it moves.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readTimeZone, watchTimeZone } from "../../src/main/device/time-zone";

describe("reading this computer's time zone", () => {
  it("reads a Mac's zone from where /etc/localtime points", async () => {
    const zone = await readTimeZone({
      platform: "darwin",
      localtime: () => "/var/db/timezone/zoneinfo/Asia/Kolkata",
      freshIntl: async () => "Asia/Calcutta",
    });

    expect(zone).toBe("Asia/Kolkata");
  });

  it("asks a fresh process on Windows, and on a Mac whose link can't be read", async () => {
    const unreadable = () => {
      throw new Error("ENOENT");
    };

    expect(
      await readTimeZone({
        platform: "win32",
        localtime: unreadable,
        freshIntl: async () => "Europe/Berlin",
      }),
    ).toBe("Europe/Berlin");
    expect(
      await readTimeZone({
        platform: "darwin",
        localtime: unreadable,
        freshIntl: async () => "Europe/Paris",
      }),
    ).toBe("Europe/Paris");
  });
});

describe("watching this computer's time zone", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("tells the engine when the zone moves, every five minutes and when asked, never twice", async () => {
    const zones = ["Asia/Kolkata", "Asia/Kolkata", "Europe/London", "Europe/London"];
    const moved = vi.fn();
    const watch = await watchTimeZone({ read: async () => zones.shift() ?? null, moved });

    expect(watch.current()).toBe("Asia/Kolkata");
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(moved).not.toHaveBeenCalled();
    await watch.check();
    expect(moved).toHaveBeenCalledWith("Europe/London");
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(moved).toHaveBeenCalledTimes(1);
    expect(watch.current()).toBe("Europe/London");
    watch.stop();
  });

  it("keeps the last zone it knew when a read finds none", async () => {
    const zones = ["Asia/Kolkata", null];
    const moved = vi.fn();
    const watch = await watchTimeZone({ read: async () => zones.shift() ?? null, moved });

    await watch.check();

    expect(watch.current()).toBe("Asia/Kolkata");
    expect(moved).not.toHaveBeenCalled();
    watch.stop();
  });
});
