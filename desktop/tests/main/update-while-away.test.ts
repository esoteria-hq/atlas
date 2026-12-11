// A downloaded update installs by itself only while the user is away.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installWhileAway } from "../../src/main/update-while-away";
import { createUpdater } from "../../src/main/updater";

const MINUTE = 60_000;

function setup() {
  const computer = { locked: true, idleSeconds: 600, ready: true, refusal: null as string | null };
  const install = vi.fn(async () => computer.refusal);
  const stop = installWhileAway({
    ready: () => computer.ready,
    away: () => ({ locked: computer.locked, idleSeconds: computer.idleSeconds }),
    install,
  });
  return { computer, install, stop };
}

describe("installing an update while the user is away", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("installs a ready update once the screen is locked and the computer idle ten minutes", async () => {
    const { install, stop } = setup();
    await vi.advanceTimersByTimeAsync(MINUTE);
    expect(install).toHaveBeenCalledOnce();
    stop();
  });

  it("waits while the screen is unlocked, the computer was used lately, or nothing is ready", async () => {
    const { computer, install, stop } = setup();
    computer.locked = false;
    await vi.advanceTimersByTimeAsync(MINUTE);
    computer.locked = true;
    computer.idleSeconds = 599;
    await vi.advanceTimersByTimeAsync(MINUTE);
    computer.idleSeconds = 3600;
    computer.ready = false;
    await vi.advanceTimersByTimeAsync(MINUTE);
    expect(install).not.toHaveBeenCalled();
    stop();
  });

  it("tries again the next minute when the install refuses, as it does while Compose is open", async () => {
    const { computer, install, stop } = setup();
    computer.refusal = "Finish or close Dictate and Compose first.";
    await vi.advanceTimersByTimeAsync(MINUTE);
    computer.refusal = null;
    await vi.advanceTimersByTimeAsync(MINUTE);
    expect(install).toHaveBeenCalledTimes(2);
    stop();
  });

  it("stops looking once stopped", async () => {
    const { install, stop } = setup();
    stop();
    await vi.advanceTimersByTimeAsync(5 * MINUTE);
    expect(install).not.toHaveBeenCalled();
  });

  it("never enters waiting or stops active work when paired with installOnItsOwn", async () => {
    let busy = true;
    let stoppedWork = 0;
    const installs: boolean[] = [];
    const updater = createUpdater({
      current: "0.4.2",
      build: "b".repeat(40),
      builtAt: null,
      compatibility: async () => null,
      busy: () => busy,
      stopWork: async () => {
        stoppedWork += 1;
        busy = false;
      },
      prepare: async () => undefined,
      driver: {
        check: async () => ({ version: "0.5.0", commit: "a".repeat(40), available: true }),
        download: async () => undefined,
        prepare: async () => undefined,
        install: (relaunch) => {
          installs.push(relaunch);
        },
      },
      receipt: { read: () => null, write: () => undefined },
      publish: () => undefined,
    });
    await updater.check();
    const stop = installWhileAway({
      ready: () => updater.state().phase === "ready" && !updater.heldBack(),
      away: () => ({ locked: true, idleSeconds: 600 }),
      install: () => updater.installOnItsOwn(true),
    });
    await vi.advanceTimersByTimeAsync(MINUTE);
    expect(updater.state().phase).toBe("ready");
    expect(stoppedWork).toBe(0);
    expect(installs).toEqual([]);

    busy = false;
    await vi.advanceTimersByTimeAsync(MINUTE);
    expect(installs).toEqual([true]);
    expect(stoppedWork).toBe(0);
    stop();
  });
});
