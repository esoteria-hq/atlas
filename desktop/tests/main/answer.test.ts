// Main answers an edge's channels where it names them (main/answer.ts): each on its Electron
// place, and a sync's handler as the window's answer.
import { expect, it, vi } from "vitest";
import type { UpdateState } from "../../src/preload/bridge";
import { custom, edge, invoke, send, sync } from "../../src/preload/edge";

const handled = new Map<string, (...args: unknown[]) => unknown>();
const heard = new Map<string, (...args: unknown[]) => unknown>();

vi.mock("electron", () => ({
  ipcMain: {
    handle: (channel: string, handler: (...args: unknown[]) => unknown) =>
      handled.set(channel, handler),
    on: (channel: string, listener: (...args: unknown[]) => unknown) =>
      heard.set(channel, listener),
  },
}));

const { answer } = await import("../../src/main/answer");

it("each handler answers its member's channel, in its place", async () => {
  const now = sync<boolean>("test:now");
  const mac = edge(
    "openAtLogin",
    { read: invoke("test:read"), set: invoke("test:set", 1) },
    { now },
  );
  const badges: unknown[] = [];
  answer(mac, { read: () => true, set: (_event, on) => on, now: () => false });
  answer(edge("dock", { setBadge: send("test:badge", 1) }), {
    setBadge: (_event, count) => void badges.push(count),
  });

  expect(await handled.get("test:read")?.({})).toBe(true);
  expect(await handled.get("test:set")?.({}, false)).toBe(false);
  const event: { returnValue?: unknown } = {};
  heard.get("test:now")?.(event);
  expect(event.returnValue).toBe(false);
  heard.get("test:badge")?.({}, 4);
  expect(badges).toEqual([4]);
});

it("a member that is one call is answered by the edge's name", async () => {
  answer(edge("thisDevice", invoke("test:device")), { thisDevice: () => "here" });
  expect(await handled.get("test:device")?.({})).toBe("here");
});

it("a custom part's own channel is answered by its name in the edge", () => {
  const ask = invoke<(n: number) => Promise<string>>("test:ask", 1);
  answer(
    edge(
      "connection",
      custom(() => async () => null),
      { ask },
    ),
    {
      ask: (_event, n) => String(n),
    },
  );
  expect(handled.has("test:ask")).toBe(true);
});

it("main tells a window on its edge's event, typed by the listener the member takes", async () => {
  const { tell } = await import("../../src/main/answer");
  const { updatesEdge } = await import("../../src/preload/edges/updates");
  const { powerEdge } = await import("../../src/preload/edges/power");
  const told: unknown[][] = [];
  const contents = { send: (...said: unknown[]) => void told.push(said) };
  const state = { current: "1.2.3", latest: null } as UpdateState;
  tell(contents, updatesEdge.part.onState, state);
  tell(contents, updatesEdge.channels.prepare, "save-1");
  tell(contents, powerEdge.part.onWake);
  // @ts-expect-error -- an update's state, not a word
  tell(contents, updatesEdge.part.onState, "current");
  expect(told).toEqual([
    ["atlas:update-state", state],
    ["atlas:update-prepare", "save-1"],
    ["atlas:wake"],
    ["atlas:update-state", "current"],
  ]);
});

it("an edge tsc refuses leaves main's handlers typed by the member, so its error is the one", async () => {
  const uncounted = edge("openAtLogin", {
    read: invoke("test:uncounted-read"),
    // @ts-expect-error -- openAtLogin.set takes whether it is on: its count is 1
    set: invoke("test:uncounted-set"),
  });
  answer(uncounted, { set: (_event, on) => !on });
  const sent = edge("openAtLogin", {
    // @ts-expect-error -- openAtLogin.read answers, so it is an invoke
    read: send("test:sent-read"),
    set: invoke("test:sent-set", 1),
  });
  answer(sent, { set: (_event, on) => !on });
  expect(await handled.get("test:uncounted-set")?.({}, true)).toBe(false);
});
