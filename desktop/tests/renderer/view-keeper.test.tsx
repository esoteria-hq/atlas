// The keeper of a chat's view frames (FIX-SPEC-R6 S28, S29, S32, S36): how a view opens, fails,
// is sized, told of its box, torn down, and kept apart from every other view; and which views
// are live (`live-views.ts`).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { McpAppCard } from "../../src/contract/generated";
import { CARD_MOST } from "../../src/renderer/app/views/host-context";
import { liveViews, newestOfKind } from "../../src/renderer/app/views/live-views";
import {
  createViewKeeper,
  FIRST_BOX,
  type KeeperDeps,
  SKELETON_MS,
  START_MS,
  TEARDOWN_MS,
} from "../../src/renderer/app/views/view-keeper";

const card = (id: string, server = "Company CRM", tool = "find_contact"): McpAppCard => ({
  id,
  session_id: "s-1",
  tool_call_id: `call-${id}`,
  server,
  tool,
  page_id: `page-${id}`,
  tool_input: {},
  tool_result: {},
});

function keeperWith(deps: Partial<KeeperDeps> = {}) {
  const called: unknown[] = [];
  const keeper = createViewKeeper({
    version: "1.0.0",
    callTool: (each, name, args) => {
      called.push([each.id, name, args]);
      return Promise.resolve({ result: { ok: true } });
    },
    openLink: () => undefined,
    requestMode: () => "inline",
    offer: () => false,
    reason: (error) => (error instanceof Error ? error.message : String(error)),
    ...deps,
  });
  const slot = document.createElement("div");
  document.body.append(slot);
  const open = (shown: McpAppCard, past = false) => {
    const frame = keeper.keep(shown, "atlas-page://view", past);
    keeper.adopt(shown.id, slot, "inline");
    const posted: Record<string, unknown>[] = [];
    if (!frame.contentWindow) throw new Error("no frame window");
    vi.spyOn(frame.contentWindow, "postMessage").mockImplementation((message: unknown) => {
      posted.push(message as Record<string, unknown>);
    });
    const says = (data: object) =>
      window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow }));
    return { frame, posted, says };
  };
  return { keeper, slot, open, called };
}

const rpc = (body: object) => ({ jsonrpc: "2.0", ...body });

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  document.body.replaceChildren();
  Reflect.deleteProperty(navigator, "userActivation");
});

describe("a view's frame", () => {
  it("is sealed as every view is: scripts and pointer lock, no allow, no referrer", () => {
    const { open } = keeperWith();
    const { frame } = open(card("a"));
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts allow-pointer-lock");
    expect(frame.hasAttribute("allow")).toBe(false);
    expect(frame.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(frame.dataset["view"]).toBe("a");
  });

  it("opens hidden in a box until ready, its skeleton only from 300 ms, then shows", () => {
    const { keeper, open } = keeperWith();
    const { frame, says } = open(card("b"));
    expect(frame.style.visibility).toBe("hidden");
    expect(frame.style.height).toBe(`${FIRST_BOX}px`);
    vi.advanceTimersByTime(SKELETON_MS - 1);
    expect(keeper.state("b")?.skeleton).toBe(false);
    vi.advanceTimersByTime(1);
    expect(keeper.state("b")?.skeleton).toBe(true);
    says(rpc({ id: 1, method: "ui/initialize", params: {} }));
    says(rpc({ method: "ui/notifications/initialized" }));
    expect(keeper.state("b")?.phase).toBe("loading");
    says(rpc({ method: "ui/notifications/size-changed", params: { height: 260 } }));
    expect(keeper.state("b")).toMatchObject({ phase: "ready", skeleton: false, height: 260 });
    expect(frame.style.visibility).toBe("visible");
    expect(frame.classList.contains("animate-open")).toBe(true);
  });

  it("shows 400 ms after it is ready when it never says its height", () => {
    const { keeper, open } = keeperWith();
    const { says } = open(card("c"));
    says(rpc({ id: 1, method: "ui/initialize", params: {} }));
    says(rpc({ method: "ui/notifications/initialized" }));
    vi.advanceTimersByTime(399);
    expect(keeper.state("c")?.phase).toBe("loading");
    vi.advanceTimersByTime(1);
    expect(keeper.state("c")?.phase).toBe("ready");
  });

  it("is never taller than 420 in a card, nor under 96", () => {
    const { keeper, open } = keeperWith();
    const { frame, says } = open(card("d"));
    says(rpc({ method: "ui/notifications/initialized" }));
    says(rpc({ method: "ui/notifications/size-changed", params: { height: 3000 } }));
    expect(keeper.state("d")?.height).toBe(CARD_MOST);
    expect(frame.style.height).toBe(`${CARD_MOST}px`);
    says(rpc({ method: "ui/notifications/size-changed", params: { height: 10 } }));
    expect(keeper.state("d")?.height).toBe(96);
  });

  it("has failed when it has not started 10 s after its page loaded", () => {
    const { keeper, open } = keeperWith();
    const { frame } = open(card("e"));
    frame.dispatchEvent(new Event("load"));
    vi.advanceTimersByTime(START_MS - 1);
    expect(keeper.state("e")?.phase).toBe("loading");
    vi.advanceTimersByTime(1);
    expect(keeper.state("e")?.phase).toBe("failed");
  });

  it("is told and given 300 ms before it is removed", async () => {
    const { keeper, open } = keeperWith();
    const { frame, posted, says } = open(card("f"));
    says(rpc({ method: "ui/notifications/initialized" }));
    says(rpc({ method: "ui/notifications/size-changed", params: { height: 200 } }));
    const going = keeper.release("f");
    expect(posted.at(-1)).toMatchObject({ method: "ui/resource-teardown" });
    expect(frame.isConnected).toBe(true);
    says(rpc({ id: posted.at(-1)?.["id"], result: {} }));
    await going;
    expect(frame.isConnected).toBe(false);
  });

  it("kept again while it is torn down, it gets a live frame that stays in its slot", async () => {
    const { keeper, slot, open } = keeperWith();
    const first = open(card("m"));
    first.says(rpc({ method: "ui/notifications/initialized" }));
    first.says(rpc({ method: "ui/notifications/size-changed", params: { height: 200 } }));
    const going = keeper.release("m");
    // The user leaves the chat and comes straight back, within the teardown's wait.
    const again = open(card("m"));
    vi.advanceTimersByTime(TEARDOWN_MS);
    await going;
    expect(slot.querySelector('iframe[data-view="m"]')).toBe(again.frame);
    expect(again.frame).not.toBe(first.frame);
    again.says(rpc({ id: 1, method: "ping" }));
    expect(again.posted).toContainEqual({ jsonrpc: "2.0", id: 1, result: {} });
  });

  it("stops listening to the window once it holds no views, and listens again for the next", async () => {
    const added = vi.spyOn(window, "addEventListener");
    const removed = vi.spyOn(window, "removeEventListener");
    const { keeper, open } = keeperWith();
    open(card("n"));
    const listened = added.mock.calls.filter(([type]) => type === "message" || type === "blur");
    expect(listened.map(([type]) => type).sort()).toEqual(["blur", "message"]);
    await keeper.releaseAll();
    for (const [type, heard] of listened) expect(removed).toHaveBeenCalledWith(type, heard);
    const next = open(card("o"));
    next.says(rpc({ id: 1, method: "ping" }));
    expect(next.posted).toContainEqual({ jsonrpc: "2.0", id: 1, result: {} });
  });

  it("is told, once it shows, of a box that changed while it loaded", () => {
    const resized: (() => void)[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(heard: () => void) {
          resized.push(heard);
        }
        observe() {}
        disconnect() {}
      },
    );
    const { slot, open } = keeperWith();
    const { posted, says } = open(card("p"));
    says(rpc({ id: 1, method: "ui/initialize", params: {} }));
    Object.defineProperty(slot, "clientWidth", { configurable: true, value: 640 });
    for (const heard of resized) heard();
    vi.advanceTimersByTime(SKELETON_MS);
    says(rpc({ method: "ui/notifications/initialized" }));
    says(rpc({ method: "ui/notifications/size-changed", params: { height: 200 } }));
    expect(posted).toContainEqual({
      jsonrpc: "2.0",
      method: "ui/notifications/host-context-changed",
      params: { containerDimensions: { width: 640, maxHeight: CARD_MOST } },
    });
  });

  it("never acts for another view: each frame's message is its own card's", () => {
    const { open, called } = keeperWith();
    const one = open(card("g"));
    const two = open(card("h"));
    Object.defineProperty(navigator, "userActivation", {
      configurable: true,
      value: { isActive: true, hasBeenActive: true },
    });
    two.frame.focus();
    one.says(rpc({ id: 9, method: "tools/call", params: { name: "x", arguments: {} } }));
    two.says(rpc({ id: 9, method: "tools/call", params: { name: "x", arguments: {} } }));
    // Only the focused, clicked frame's call reaches the engine, and for its own card.
    expect(called).toEqual([["h", "x", {}]]);
  });

  it("a past view is refused everything that acts, before anything runs", () => {
    const { open, called } = keeperWith();
    const { frame, posted, says } = open(card("i"), true);
    Object.defineProperty(navigator, "userActivation", {
      configurable: true,
      value: { isActive: true, hasBeenActive: true },
    });
    frame.focus();
    for (const [id, method] of [
      [1, "tools/call"],
      [2, "ui/open-link"],
      [3, "ui/message"],
      [4, "ui/request-display-mode"],
    ] as const)
      says(
        rpc({ id, method, params: { name: "x", url: "https://a.example", mode: "fullscreen" } }),
      );
    expect(called).toEqual([]);
    expect(posted.filter((each) => "error" in each)).toHaveLength(4);
  });
});

describe("which views are live", () => {
  it("keeps one frame for five views of one kind; the four older are past", () => {
    const cards = ["1", "2", "3", "4", "5"].map((id) => card(id));
    const live = liveViews(cards);
    expect(live.get("5")).toBe("frame");
    expect([..."1234"].map((id) => live.get(id))).toEqual(["past", "past", "past", "past"]);
    expect(newestOfKind(cards, cards[0] ?? card("x"))?.id).toBe("5");
  });

  it("mounts three frames or fewer for eight seeded cards", () => {
    const cards = [..."abcdefgh"].map((id, n) => card(id, `Server ${n % 5}`));
    const live = liveViews(cards);
    expect([...live.values()].filter((each) => each === "frame").length).toBeLessThanOrEqual(3);
  });

  it("mounts three frames for six kinds; the rest are rows", () => {
    const cards = ["a", "b", "c", "d", "e", "f"].map((id) => card(id, `Server ${id}`));
    const live = liveViews(cards);
    expect([...live.values()].filter((each) => each === "frame")).toHaveLength(3);
    expect(live.get("f")).toBe("frame");
    expect(live.get("a")).toBe("row");
  });
});
