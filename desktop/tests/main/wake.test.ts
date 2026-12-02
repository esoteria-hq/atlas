// The computer waking from sleep, or its screen unlocked, reaches every window (`atlas:wake`) and
// main's own connections, so each checks its engine socket at once instead of waiting out its
// heartbeat with a socket the OS killed while it slept.
import { EventEmitter } from "node:events";
import { beforeEach, expect, it, vi } from "vitest";

const power = new EventEmitter();
const sent: string[][] = [];
const window = (name: string) => ({
  webContents: { send: (channel: string) => sent.push([name, channel]) },
});
let windows = [window("main"), window("capsule")];

vi.mock("electron", () => ({
  powerMonitor: power,
  BrowserWindow: { getAllWindows: () => windows },
}));

const { tellOnWake } = await import("../../src/main/wake");

beforeEach(() => {
  sent.length = 0;
  power.removeAllListeners();
  windows = [window("main"), window("capsule")];
});

it.each(["resume", "unlock-screen"])("%s reaches every window and main's connections", (event) => {
  const checked: string[] = [];
  tellOnWake([{ checkNow: () => checked.push("compose") }]);

  power.emit(event);

  expect(sent).toEqual([
    ["main", "atlas:wake"],
    ["capsule", "atlas:wake"],
  ]);
  expect(checked).toEqual(["compose"]);
});

it("going to sleep or locking the screen tells nobody", () => {
  tellOnWake([]);
  power.emit("suspend");
  power.emit("lock-screen");
  expect(sent).toEqual([]);
});

it("stops telling once stopped", () => {
  const stop = tellOnWake([]);
  stop();
  power.emit("resume");
  expect(sent).toEqual([]);
});
