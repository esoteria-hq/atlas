// A page whose load was waiting for its answer when Chromium's network service went is loaded
// again: that load never finishes on its own (a new Windows PC's first launch showed "Atlas
// couldn't start" 60 seconds later), and loading again opens the page.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  NETWORK_SERVICE,
  type GoneProcess,
  type LoadingPage,
  reloadOnNetworkRestart,
} from "../../src/main/network-restart";

class FakePage implements LoadingPage {
  reloads = 0;
  destroyed = false;
  constructor(private waiting: boolean) {}
  isWaitingForResponse() {
    return this.waiting;
  }
  isDestroyed() {
    return this.destroyed;
  }
  reload() {
    this.reloads += 1;
    this.waiting = false;
  }
}

function watching(pages: FakePage[]) {
  let gone: ((event: unknown, details: GoneProcess) => void) | null = null;
  const logged: string[] = [];
  reloadOnNetworkRestart(
    {
      on: (_name, listener) => {
        gone = listener;
      },
    },
    () => pages,
    (line) => logged.push(line),
  );
  return {
    logged,
    goes: (details: Partial<GoneProcess> = {}) => {
      gone?.({}, { type: "Utility", reason: "crashed", serviceName: NETWORK_SERVICE, ...details });
      vi.advanceTimersByTime(0);
    },
  };
}

describe("a load cut off by the network service going", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("loads a page still waiting for its answer again", () => {
    const opening = new FakePage(true);
    const { goes, logged } = watching([opening]);
    goes();
    expect(opening.reloads).toBe(1);
    expect(logged).toEqual([
      "[main] the network service went (crashed) while 1 page was loading: loading it again",
    ]);
  });

  it("leaves a page that already has its answer as it is", () => {
    const open = new FakePage(false);
    const { goes, logged } = watching([open]);
    goes();
    expect(open.reloads).toBe(0);
    expect(logged).toEqual([]);
  });

  it("loads again only the pages still waiting", () => {
    const open = new FakePage(false);
    const opening = new FakePage(true);
    const closed = new FakePage(true);
    closed.destroyed = true;
    const { goes } = watching([open, opening, closed]);
    goes({ reason: "killed" });
    expect([open.reloads, opening.reloads, closed.reloads]).toEqual([0, 1, 0]);
  });

  it("does nothing when another process goes", () => {
    const opening = new FakePage(true);
    const { goes } = watching([opening]);
    goes({ serviceName: "audio.mojom.AudioService" });
    goes({ type: "GPU", serviceName: undefined });
    expect(opening.reloads).toBe(0);
  });

  it("does nothing when the network service ends as Atlas quits", () => {
    const opening = new FakePage(true);
    const { goes } = watching([opening]);
    goes({ reason: "clean-exit" });
    expect(opening.reloads).toBe(0);
  });
});
