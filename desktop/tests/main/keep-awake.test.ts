// Keep Mac awake while plugged in: what the Mac's power state, the user's choice and the engine
// Atlas connects to make of the one sleep hold, through Electron's power events as macOS sends
// them. Only Electron's power monitor and sleep blocker are stand-ins; the profile is real files.
import { EventEmitter } from "node:events";
import { mkdtempSync, renameSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { MenuItemConstructorOptions } from "electron";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TrayPorts } from "../../src/main/tray";

const mac = { onBattery: false };
const power = new EventEmitter();
const holds = { next: 1, live: new Map<number, string>(), asked: [] as string[] };

const menuBar = {
  rows: [] as MenuItemConstructorOptions[],
  events: new Map<string, () => void>(),
};

vi.mock("electron", () => ({
  app: { on: () => undefined, quit: () => undefined },
  nativeImage: {
    createFromPath: () => ({ setTemplateImage: () => undefined, isEmpty: () => false }),
  },
  Menu: {
    buildFromTemplate: (rows: MenuItemConstructorOptions[]) =>
      Object.assign(rows, { items: [], on: () => undefined }),
  },
  Tray: class {
    setToolTip() {}
    setTitle() {}
    on(event: string, listener: () => void) {
      menuBar.events.set(event, listener);
    }
    popUpContextMenu(rows: MenuItemConstructorOptions[]) {
      menuBar.rows = rows;
    }
  },
  powerMonitor: Object.assign(power, { isOnBatteryPower: () => mac.onBattery }),
  powerSaveBlocker: {
    start: (type: string) => {
      holds.asked.push(type);
      const id = holds.next++;
      holds.live.set(id, type);
      return id;
    },
    stop: (id: number) => {
      holds.live.delete(id);
    },
  },
}));

const { keepAwakeWhilePluggedIn } = await import("../../src/main/keep-awake");
const { readKeepAwake } = await import("../../src/main/desktop-state");
const { createTray } = await import("../../src/main/tray");

const stops: (() => void)[] = [];

beforeEach(() => {
  mac.onBattery = false;
  power.removeAllListeners();
  holds.live.clear();
  holds.asked.length = 0;
});

afterEach(() => {
  for (const stop of stops.splice(0)) stop();
});

function profile(): string {
  return mkdtempSync(join(tmpdir(), "atlas-keep-awake-"));
}

/** Swaps a whole new client.json in, as the installer and a sign-in do. */
function engine(home: string, at: "this mac" | "esoteria" | "another computer"): void {
  const client = {
    "this mac": { server_url: "http://127.0.0.1:8765", token: "t", self_hosted: true },
    esoteria: { server_url: "https://atlas.esoteria.ai", token: "t" },
    "another computer": { server_url: "http://192.168.1.20:8765", token: "t", self_hosted: true },
  }[at];
  writeFileSync(join(home, "client.json.next"), JSON.stringify(client));
  renameSync(join(home, "client.json.next"), join(home, "client.json"));
}

function start(home: string, platform: NodeJS.Platform = "darwin") {
  const keepAwake = keepAwakeWhilePluggedIn({
    clientFile: join(home, "client.json"),
    stateFile: join(home, "desktop-state.json"),
    platform,
    log: () => undefined,
  });
  stops.push(keepAwake.stop);
  return keepAwake;
}

const held = () => [...holds.live.values()];
const plugIn = () => {
  mac.onBattery = false;
  power.emit("on-ac");
};
const unplug = () => {
  mac.onBattery = true;
  power.emit("on-battery");
};

describe("on a Mac running its own Atlas", () => {
  it("is offered, off until the user chooses it, and holds nothing while off", () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    expect(keepAwake.offered()).toBe(true);
    expect(keepAwake.chosen()).toBe(false);
    unplug();
    plugIn();
    expect(held()).toEqual([]);
  });

  it("chosen while plugged in, keeps the Mac from idle sleep and never keeps the display on", () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    keepAwake.choose(true);
    expect(held()).toEqual(["prevent-app-suspension"]);
    expect(holds.asked).not.toContain("prevent-display-sleep");
    expect(keepAwake.chosen()).toBe(true);
  });

  it("lets go the moment the Mac goes on battery, and takes it again when plugged back in", () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    keepAwake.choose(true);
    unplug();
    expect(held()).toEqual([]);
    unplug();
    expect(held()).toEqual([]);
    plugIn();
    expect(held()).toEqual(["prevent-app-suspension"]);
    plugIn();
    expect(held()).toEqual(["prevent-app-suspension"]);
  });

  it("chosen on battery, holds nothing until the Mac is plugged in", () => {
    const home = profile();
    engine(home, "this mac");
    mac.onBattery = true;
    const keepAwake = start(home);
    keepAwake.choose(true);
    expect(held()).toEqual([]);
    plugIn();
    expect(held()).toEqual(["prevent-app-suspension"]);
  });

  it("switched off, lets go at once and stays off across plugging in", () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    keepAwake.choose(true);
    keepAwake.choose(false);
    expect(held()).toEqual([]);
    unplug();
    plugIn();
    expect(held()).toEqual([]);
    expect(keepAwake.chosen()).toBe(false);
  });

  it("keeps the choice in this profile, so the next launch plugged in holds again", () => {
    const home = profile();
    engine(home, "this mac");
    const first = start(home);
    first.choose(true);
    first.stop();
    expect(held()).toEqual([]);
    expect(readKeepAwake(join(home, "desktop-state.json"))).toBe(true);

    const next = start(home);
    expect(next.chosen()).toBe(true);
    expect(held()).toEqual(["prevent-app-suspension"]);

    const otherProfile = profile();
    engine(otherProfile, "this mac");
    next.stop();
    expect(start(otherProfile).chosen()).toBe(false);
    expect(held()).toEqual([]);
  });

  it("lets go when Atlas quits, and hears no power change after", () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    keepAwake.choose(true);
    keepAwake.stop();
    expect(held()).toEqual([]);
    unplug();
    plugIn();
    keepAwake.choose(true);
    expect(held()).toEqual([]);
    expect(power.listenerCount("on-ac")).toBe(0);
    expect(power.listenerCount("on-battery")).toBe(0);
  });

  it("lets go when the profile switches to an engine elsewhere, and holds again on switching back", async () => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home);
    keepAwake.choose(true);
    engine(home, "esoteria");
    await vi.waitFor(() => expect(held()).toEqual([]), { timeout: 3000 });
    expect(keepAwake.offered()).toBe(false);
    plugIn();
    expect(held()).toEqual([]);
    engine(home, "this mac");
    await vi.waitFor(() => expect(held()).toEqual(["prevent-app-suspension"]), { timeout: 3000 });
  });
});

describe("where the engine doesn't run on this Mac", () => {
  it.each(["esoteria", "another computer"] as const)(
    "connected to %s, is not offered and holds nothing even if chosen before",
    (at) => {
      const home = profile();
      engine(home, "this mac");
      start(home).choose(true);
      for (const stop of stops.splice(0)) stop();
      engine(home, at);
      const keepAwake = start(home);
      expect(keepAwake.offered()).toBe(false);
      plugIn();
      expect(held()).toEqual([]);
    },
  );

  it("with no client.json yet, is not offered", () => {
    expect(start(profile()).offered()).toBe(false);
    plugIn();
    expect(held()).toEqual([]);
  });

  it.each(["win32", "linux"] as const)("on %s, is not offered and holds nothing", (platform) => {
    const home = profile();
    engine(home, "this mac");
    const keepAwake = start(home, platform);
    keepAwake.choose(true);
    plugIn();
    expect(keepAwake.offered()).toBe(false);
    expect(held()).toEqual([]);
  });
});

describe("from the menu bar's Atlas menu", () => {
  const LABEL = "Keep Mac awake while plugged in";

  function trayOver(keepAwake: TrayPorts["keepAwake"]) {
    vi.stubGlobal("process", { ...process, platform: "darwin" });
    createTray({
      state: () => ({
        onboarded: true,
        keysReady: true,
        micAllowed: true,
        connection: "open",
        reach: "open",
        dictate: "idle",
        compose: "idle",
        meeting: { state: "idle" },
        update: {
          current: "0.1.0",
          latest: null,
          available: false,
          tooOld: false,
          checks: false,
          canUpdate: false,
          phase: "idle",
        },
      }),
      onChange: () => () => undefined,
      open: () => undefined,
      dictate: () => undefined,
      compose: () => undefined,
      record: async () => undefined,
      install: async () => null,
      notice: () => undefined,
      keepAwake,
    });
    vi.unstubAllGlobals();
    return () => {
      menuBar.events.get("click")?.();
      return menuBar.rows.find((row) => row.label === LABEL);
    };
  }

  it("is a checkbox the user turns on and off, which holds and lets go", () => {
    const home = profile();
    engine(home, "this mac");
    const open = trayOver(start(home));
    const unchecked = open();
    expect(unchecked).toMatchObject({ type: "checkbox", checked: false });

    unchecked?.click?.({} as never, {} as never, {} as never);
    expect(held()).toEqual(["prevent-app-suspension"]);
    const checked = open();
    expect(checked).toMatchObject({ type: "checkbox", checked: true });

    checked?.click?.({} as never, {} as never, {} as never);
    expect(held()).toEqual([]);
    expect(open()).toMatchObject({ checked: false });
  });

  it("is left out where the engine doesn't run on this Mac", () => {
    const home = profile();
    engine(home, "esoteria");
    expect(trayOver(start(home))()).toBeUndefined();
  });
});
