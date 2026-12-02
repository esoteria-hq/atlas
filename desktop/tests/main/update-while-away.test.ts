// A downloaded update installs by itself only while the user is away: the screen locked and the
// computer idle ten minutes, with nothing of the user's running.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installWhileAway } from "../../src/main/update-while-away";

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
});
