// A window whose page process dies is reloaded, not left blank; one that keeps dying stops
// reloading and asks the user to reload it or quit.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CRASHES_BEFORE_ASKING,
  CRASH_WINDOW_MS,
  type CrashablePage,
  type GoneDetails,
  recoverRenderer,
} from "../../src/main/renderer-recovery";

class FakePage implements CrashablePage {
  reloads = 0;
  destroyed = false;
  private gone: ((event: unknown, details: GoneDetails) => void) | null = null;
  on(_name: "render-process-gone", listener: (event: unknown, details: GoneDetails) => void) {
    this.gone = listener;
  }
  reload() {
    this.reloads += 1;
  }
  isDestroyed() {
    return this.destroyed;
  }
  dies(reason: GoneDetails["reason"] = "crashed", exitCode = 11) {
    this.gone?.({}, { reason, exitCode });
    vi.advanceTimersByTime(0);
  }
}

function recovering(answer: "reload" | "quit" = "reload", held = () => false) {
  const page = new FakePage();
  const logged: string[] = [];
  const asked: string[] = [];
  let quits = 0;
  let gone = 0;
  let settle: () => void = () => undefined;
  recoverRenderer(page, {
    name: "Atlas's window",
    asking: "Atlas's window keeps closing unexpectedly.",
    log: (line) => logged.push(line),
    ask: (words) => {
      asked.push(words);
      return new Promise((resolve) => {
        settle = () => resolve(answer);
      });
    },
    quit: () => {
      quits += 1;
    },
    gone: () => {
      gone += 1;
    },
    held,
  });
  return {
    page,
    logged,
    asked,
    answer: async () => {
      settle();
      await vi.advanceTimersByTimeAsync(0);
    },
    quits: () => quits,
    gone: () => gone,
  };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("a window whose page process dies", () => {
  it("is reloaded, and the death is logged with its reason and exit code", () => {
    const { page, logged, gone } = recovering();
    page.dies("oom", 9);

    expect(page.reloads).toBe(1);
    expect(gone()).toBe(1);
    expect(logged).toEqual([expect.stringMatching(/Atlas's window.*oom.*9/)]);
  });

  it("is left alone when its page closed cleanly", () => {
    const { page, gone } = recovering();
    page.dies("clean-exit", 0);
    expect(page.reloads).toBe(0);
    expect(gone()).toBe(0);
  });

  it("isn't reloaded once destroyed", () => {
    const { page } = recovering();
    page.destroyed = true;
    page.dies();
    expect(page.reloads).toBe(0);
  });

  it("keeps reloading while its deaths are spread out", () => {
    const { page, asked } = recovering();
    for (let death = 0; death < CRASHES_BEFORE_ASKING * 3; death++) {
      page.dies();
      vi.advanceTimersByTime(CRASH_WINDOW_MS / CRASHES_BEFORE_ASKING + 1);
    }
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING * 3);
    expect(asked).toEqual([]);
  });

  it("stops reloading when it keeps dying, and asks; Reload starts it over", async () => {
    const { page, asked, answer, quits } = recovering("reload");
    for (let death = 0; death < CRASHES_BEFORE_ASKING; death++) page.dies();
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING);

    page.dies();
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING);
    expect(asked).toEqual(["Atlas's window keeps closing unexpectedly."]);

    await answer();
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING + 1);
    expect(quits()).toBe(0);

    page.dies();
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING + 2);
    expect(asked).toHaveLength(1);
  });

  it("quits Atlas when the user answers Quit", async () => {
    const { page, answer, quits } = recovering("quit");
    for (let death = 0; death <= CRASHES_BEFORE_ASKING; death++) page.dies();

    await answer();
    expect(page.reloads).toBe(CRASHES_BEFORE_ASKING);
    expect(quits()).toBe(1);
  });

  it("is neither reloaded nor asked about while the could-not-start window stands in for it", () => {
    const { page, asked, logged } = recovering("reload", () => true);
    for (let death = 0; death <= CRASHES_BEFORE_ASKING; death++) page.dies();
    expect(page.reloads).toBe(0);
    expect(asked).toEqual([]);
    expect(logged).toHaveLength(CRASHES_BEFORE_ASKING + 1);
  });
});
