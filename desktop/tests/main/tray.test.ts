// The rep's native menu, observed through Electron's menu and tray boundary.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MenuItemConstructorOptions } from "electron";
import type { TrayPorts, TrayState } from "../../src/main/tray";
import { createTray } from "../../src/main/tray";
import { SignInState } from "../../src/main/sign-in";
import type { ConnectionState } from "../../src/shared/chat-socket";
import { DEFAULT_KEYS } from "../../src/shared/keys";
import { HEALTHY } from "../../src/shared/key-health";
import type { Reach } from "../../src/shared/reach";

const native = vi.hoisted(() => ({
  rows: [] as MenuItemConstructorOptions[],
  events: new Map<string, () => void>(),
  quit: vi.fn(),
  iconPath: "",
  iconLoads: true,
  template: false,
  title: "",
  // The menu set on the icon itself, which a tray that hears no click opens (Linux's).
  contextMenu: null as MenuItemConstructorOptions[] | null,
  changed: (() => undefined) as () => void,
}));
vi.mock("electron", () => ({
  app: { on: vi.fn(), quit: native.quit },
  nativeImage: {
    createFromPath: (path: string) => {
      native.iconPath = path;
      return {
        setTemplateImage: (on: boolean) => {
          native.template = on;
        },
        isEmpty: () => !native.iconLoads,
      };
    },
  },
  Menu: {
    buildFromTemplate: (rows: MenuItemConstructorOptions[]) => {
      native.rows = rows;
      // A menu also tells whoever listens when it opens and closes (menu-quiet.ts).
      return Object.assign(rows, { items: [], on: () => undefined });
    },
  },
  Tray: class {
    setToolTip() {}
    setTitle(title: string) {
      native.title = title;
    }
    on(event: string, listener: () => void) {
      native.events.set(event, listener);
    }
    setContextMenu(rows: MenuItemConstructorOptions[]) {
      native.contextMenu = rows;
    }
    popUpContextMenu(rows: MenuItemConstructorOptions[]) {
      native.rows = rows;
    }
  },
}));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

beforeEach(() => {
  vi.stubGlobal("process", { ...process, platform: "darwin" });
  native.rows = [];
  native.events.clear();
  native.iconLoads = true;
  native.title = "";
  native.contextMenu = null;
  vi.clearAllMocks();
});

function menu() {
  const state: TrayState = {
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
  };
  const ports: TrayPorts = {
    state: () => state,
    onChange: (listener) => {
      native.changed = listener;
      return () => undefined;
    },
    open: vi.fn(),
    dictate: vi.fn(),
    compose: vi.fn(),
    record: vi.fn(async () => undefined),
    install: vi.fn(async () => null),
    notice: vi.fn(),
  };
  createTray(ports);
  return { state, ports };
}

// Live 2026-10-22 the menu bar had no Atlas at all: 0.1.2 shipped without the icon's file.
it("on a Mac draws the logo's tile from the shipped resources in its own colours, and only an icon that failed shows the name", () => {
  menu();
  expect(native.iconPath).toMatch(/resources[\\/]trayIcon\.png$/);
  expect(native.template).toBe(false);
  expect(native.title).toBe("");
  for (const file of ["trayIcon.png", "trayIcon@2x.png"])
    expect(existsSync(join(__dirname, "..", "..", "resources", file))).toBe(true);

  native.iconLoads = false;
  menu();
  expect(native.title).toBe("Atlas");
});

it("shows the agreed quick controls, Connectors and Settings without approvals or unavailable updates", () => {
  menu();
  expect(native.rows.filter((row) => row.type !== "separator").map((row) => row.label)).toEqual([
    "Atlas · Connected",
    "Open Atlas",
    "Start dictation (fn)",
    "Compose",
    "Record a meeting",
    "Connectors",
    "Settings",
    "Quit Atlas",
  ]);
});

it("refreshes status and Stop actions whenever the rep opens the icon menu", () => {
  const { state } = menu();
  state.dictate = "listening";
  native.events.get("click")?.();
  expect(native.rows[0]?.label).toBe("Atlas · Listening");
  expect(native.rows.find((row) => row.label === "Stop dictation   fn")?.enabled).not.toBe(false);
  state.dictate = "idle";
  state.meeting = { state: "recording", started_at: new Date(Date.now() - 64_000).toISOString() };
  native.events.get("click")?.();
  expect(native.rows[0]?.label).toBe("Atlas · Recording 1:04");
  expect(native.rows.find((row) => row.label === "Stop recording")?.enabled).not.toBe(false);
});

it.each([
  [{ onboarded: false }, "Atlas · Finish setup"],
  [{ keysReady: false }, "Atlas · Keys unavailable"],
  [{ micAllowed: false }, "Atlas · Mic blocked"],
  [{ connection: "connecting", reach: "unknown" }, "Atlas · Checking connection…"],
  [{ connection: "connecting", reach: "checking" }, "Atlas · Checking connection…"],
  [{ connection: "reconnecting", reach: "reconnecting" }, "Atlas · Reconnecting…"],
  [{ connection: "reconnecting", reach: "offline" }, "Atlas · Offline"],
  [{ connection: "reconnecting", reach: "signed-out" }, "Atlas · Signed out"],
])("reports missing readiness honestly and disables voice starts: %s", (change, label) => {
  const { state } = menu();
  Object.assign(state, change);
  native.events.get("click")?.();
  expect(native.rows[0]?.label).toBe(label);
  expect(native.rows.find((row) => row.label === "Start dictation (fn)")?.enabled).toBe(false);
  expect(native.rows.find((row) => row.label === "Compose")?.enabled).toBe(false);
});

const SERVER = { serverUrl: "https://dana.atlas.example.com", token: "user-token" };

/** Compose's socket, as much of it as main's sign-in state follows and nudges. */
function composeSocket() {
  const listeners = new Set<(state: ConnectionState) => void>();
  const socket: {
    state: ConnectionState;
    reachable: () => void;
    onState(listener: (state: ConnectionState) => void): () => void;
    move(state: ConnectionState): void;
  } = {
    state: "connecting",
    reachable: vi.fn(),
    onState(listener: (state: ConnectionState) => void) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    move(state: ConnectionState) {
      socket.state = state;
      for (const listener of listeners) listener(state);
    },
  };
  return socket;
}

/** Main as it runs: its sign-in state following Compose's socket and hearing what the window
 * reports of its own chat socket, the server answering its checks or not, and the tray over it.
 * `both()`: what the tray says and what main last told the window, side by side. */
function mainSide() {
  vi.useFakeTimers();
  const server = { up: true };
  vi.stubGlobal("fetch", async () => {
    if (!server.up) throw new TypeError("fetch failed");
    return new Response(null, { status: 200 });
  });
  const signIn = new SignInState();
  const compose = composeSocket();
  signIn.follow(compose, () => SERVER);
  let told: Reach = signIn.reach;
  signIn.onReach((reach) => {
    told = reach;
  });
  const { state } = menu();
  const both = () => {
    Object.assign(state, { connection: compose.state, reach: signIn.reach });
    native.events.get("click")?.();
    return [native.rows[0]?.label, told];
  };
  /** `ms` pass, the window asking main's check each second while its socket is down. */
  const checks = async (ms: number) => {
    for (let passed = 0; passed < ms; passed += 1_000) {
      void signIn.check(SERVER);
      await vi.advanceTimersByTimeAsync(1_000);
    }
  };
  const window = (socket: ConnectionState) => signIn.windowSocket(socket);
  compose.move("open");
  window("open");
  return { both, checks, compose, window, server };
}

const CONNECTED = ["Atlas · Connected", "open"];
const RECONNECTING = ["Atlas · Reconnecting…", "reconnecting"];
const OFFLINE = ["Atlas · Offline", "offline"];

// The real-app run 2026-11-10-18-51-52-20: each followed its own socket, so the tray said
// Reconnecting for 6 s after a restart while the window was connected, Reconnecting with no banner
// after a pause, and Connected 2 s before the window after a recovery.
describe("the tray and the window read one connection state", () => {
  it("a restart says Reconnecting in both, and Connected in both once the window's socket is back", async () => {
    const { both, checks, compose, window, server } = mainSide();
    expect(both()).toEqual(CONNECTED);

    server.up = false;
    compose.move("reconnecting");
    window("reconnecting");
    await checks(2_000);
    expect(both()).toEqual(RECONNECTING);

    server.up = true;
    window("open");
    expect(both()).toEqual(CONNECTED);
    // Compose's socket, waiting its turn, dials now rather than at the end of its wait.
    expect(compose.reachable).toHaveBeenCalled();
    await checks(6_000);
    expect(both()).toEqual(CONNECTED);
  });

  it("a pause that drops Compose's socket first changes neither until the window's drops too", async () => {
    const { both, checks, compose, window, server } = mainSide();
    server.up = false;
    compose.move("reconnecting");
    await checks(5_000);
    expect(both()).toEqual(CONNECTED);

    window("reconnecting");
    await checks(1_000);
    expect(both()).toEqual(RECONNECTING);
  });

  it("a recovery says Connected in both at the same moment, whichever socket opens first", async () => {
    const { both, checks, compose, window, server } = mainSide();
    server.up = false;
    compose.move("reconnecting");
    window("reconnecting");
    await checks(21_000);
    expect(both()).toEqual(OFFLINE);

    server.up = true;
    compose.move("open");
    expect(both()).toEqual(CONNECTED);
  });

  it("says Offline only once Atlas has been out of reach 20 s with its checks failing; a quick restart never does", async () => {
    const { both, checks, compose, window, server } = mainSide();
    server.up = false;
    compose.move("reconnecting");
    window("reconnecting");
    for (let second = 0; second < 19; second += 1) {
      await checks(1_000);
      expect(both()).toEqual(RECONNECTING);
    }
    await checks(1_000);
    expect(both()).toEqual(OFFLINE);

    // Back, then a quick restart: 15 s out of reach is still Reconnecting.
    server.up = true;
    window("open");
    expect(both()).toEqual(CONNECTED);
    server.up = false;
    window("reconnecting");
    await checks(15_000);
    expect(both()).toEqual(RECONNECTING);
  });

  it("counts the 20 s from the last check the server answered, not from the drop", async () => {
    const { both, checks, compose, window, server } = mainSide();
    compose.move("reconnecting");
    window("reconnecting");
    // The server answers every check for 25 s (its last at 24 s), then stops.
    await checks(25_000);
    server.up = false;
    await checks(1_000);
    expect(both()).toEqual(RECONNECTING);
    // 19 s after the last answer.
    await checks(17_000);
    expect(both()).toEqual(RECONNECTING);
    await checks(2_000);
    expect(both()).toEqual(OFFLINE);
  });

  it("out of reach 20 s while the server answers its checks is still Reconnecting", async () => {
    const { both, checks, compose, window } = mainSide();
    compose.move("reconnecting");
    window("reconnecting");
    await checks(30_000);
    expect(both()).toEqual(RECONNECTING);
  });
});

it("starts voice after the menu closes, opens the selected pages, and reports an update refusal", async () => {
  vi.useFakeTimers();
  const { ports, state } = menu();
  const click = (label: string) =>
    native.rows.find((row) => row.label === label)?.click?.({} as never, {} as never, {} as never);
  click("Start dictation (fn)");
  expect(ports.dictate).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(0);
  expect(ports.dictate).toHaveBeenCalledOnce();
  click("Compose");
  await vi.advanceTimersByTimeAsync(0);
  expect(ports.compose).toHaveBeenCalledOnce();
  click("Connectors");
  click("Settings");
  expect(ports.open).toHaveBeenCalledWith("connectors");
  expect(ports.open).toHaveBeenCalledWith("settings");
  state.update = { ...state.update, available: true, canUpdate: true, phase: "downloading" };
  native.events.get("click")?.();
  expect(native.rows.some((row) => row.label === "Restart to update")).toBe(false);
  state.update.phase = "ready";
  native.events.get("click")?.();
  vi.mocked(ports.install).mockResolvedValue("Finish Dictate before updating Atlas.");
  click("Restart to update");
  await vi.advanceTimersByTimeAsync(0);
  expect(ports.notice).toHaveBeenCalledWith("Finish Dictate before updating Atlas.");
  vi.useRealTimers();
});

it("a stale Stop recording item cannot start another recording", () => {
  const { state, ports } = menu();
  state.meeting = { state: "recording" };
  native.events.get("click")?.();
  const stop = native.rows.find((row) => row.label === "Stop recording");
  state.meeting = { state: "idle" };
  stop?.click?.({} as never, {} as never, {} as never);
  expect(ports.record).not.toHaveBeenCalled();
});

it("shows Windows shortcuts and opens Atlas on click, the menu on right click", () => {
  vi.stubGlobal("process", { ...process, platform: "win32" });
  const { ports } = menu();
  expect(native.rows.find((row) => row.label === "Start dictation (Right Ctrl)")).toBeDefined();
  expect(native.rows.find((row) => row.label === "Compose")?.accelerator).toBe("Alt+Shift+Space");
  native.events.get("click")?.();
  expect(ports.open).toHaveBeenCalledWith();
  native.events.get("right-click")?.();
  expect(native.rows[0]?.label).toBe("Atlas · Connected");
});

// Linux has no helper, so fn is never heard there: Dictate is its backup chord.
it("names Dictate's key as each computer hears it: fn, Right Ctrl, Alt+Shift+Space on Linux", () => {
  const said = (platform: string) => {
    vi.stubGlobal("process", { ...process, platform });
    menu();
    native.events.get("right-click")?.();
    return native.rows.find((row) => String(row.label).startsWith("Start dictation"))?.label;
  };
  expect(said("darwin")).toBe("Start dictation (fn)");
  expect(said("win32")).toBe("Start dictation (Right Ctrl)");
  expect(said("linux")).toBe("Start dictation (Alt+Shift+Space)");
});

it("on Linux names the backup Dictate is on while another app holds Alt+Shift+Space", () => {
  vi.stubGlobal("process", { ...process, platform: "linux" });
  const { state } = menu();
  state.keysHealth = {
    ...HEALTHY,
    trouble: "helper_missing",
    backup: { code: "Space", keycode: 49, modifiers: ["control", "shift"] },
  };
  native.events.get("right-click")?.();
  expect(native.rows.find((row) => String(row.label).startsWith("Start dictation"))?.label).toBe(
    "Start dictation (Ctrl+Shift+Space)",
  );
});

it("on Linux names no key another app holds: Dictate and Compose with every key taken", () => {
  vi.stubGlobal("process", { ...process, platform: "linux" });
  const { state } = menu();
  state.keysHealth = {
    ...HEALTHY,
    trouble: "helper_missing",
    backup: null,
    taken: ["dictate", "compose"],
  };
  native.events.get("right-click")?.();
  const row = (start: string) => native.rows.find((each) => String(each.label).startsWith(start));
  expect(row("Start dictation")?.label).toBe("Start dictation");
  expect(row("Compose")?.accelerator).toBeUndefined();
});

// Linux's tray (StatusNotifierItem) tells Atlas of no click and can't pop a menu up: it opens the
// menu set on the icon, so that menu is set there and set again as the state changes.
it("on Linux sets its menu on the icon and keeps it current as the Dictate key changes", () => {
  vi.stubGlobal("process", { ...process, platform: "linux" });
  const { state } = menu();
  const dictation = () =>
    native.contextMenu?.find((row) => String(row.label).startsWith("Start dictation"))?.label;

  expect(dictation()).toBe("Start dictation (Alt+Shift+Space)");
  state.keysHealth = {
    ...HEALTHY,
    trouble: "helper_missing",
    backup: { code: "Space", keycode: 49, modifiers: ["control", "shift"] },
  };
  native.changed();
  expect(dictation()).toBe("Start dictation (Ctrl+Shift+Space)");
});

it.each(["darwin", "win32"])("on %s leaves the icon's menu to its click", (platform) => {
  vi.stubGlobal("process", { ...process, platform });
  menu();
  native.changed();
  expect(native.contextMenu).toBeNull();
});

// A Mac has Help, Save a debug report… in its menu bar (app-menu.ts); Windows and Linux have no
// menu bar, so the tray's menu carries it.
it("offers Save a debug report… off a Mac, where there is no Help menu", () => {
  vi.stubGlobal("process", { ...process, platform: "win32" });
  const debugReport = vi.fn();
  const { ports } = menu();
  createTray({ ...ports, debugReport });
  native.events.get("right-click")?.();

  const labels = native.rows.filter((row) => row.type !== "separator").map((row) => row.label);
  expect(labels.slice(-3)).toEqual(["Settings", "Save a debug report…", "Quit Atlas"]);
  native.rows
    .find((row) => row.label === "Save a debug report…")
    ?.click?.({} as never, {} as never, {} as never);
  expect(debugReport).toHaveBeenCalledTimes(1);

  vi.stubGlobal("process", { ...process, platform: "darwin" });
  createTray({ ...ports, debugReport });
  native.events.get("right-click")?.();
  expect(native.rows.find((row) => row.label === "Save a debug report…")).toBeUndefined();
});

it("recording and Stop remain visible while offline or permissions have been revoked", () => {
  const { state } = menu();
  Object.assign(state, { connection: "reconnecting", reach: "offline", micAllowed: false });
  state.meeting = { state: "recording" };
  native.events.get("click")?.();
  expect(native.rows[0]?.label).toBe("Atlas · Recording");
  expect(native.rows.find((row) => row.label === "Stop recording")?.enabled).toBe(true);
});

it("a deferred voice start is dropped if the connection closes before the menu returns focus", async () => {
  vi.useFakeTimers();
  const { state, ports } = menu();
  native.rows
    .find((row) => row.label === "Start dictation (fn)")
    ?.click?.({} as never, {} as never, {} as never);
  state.connection = "reconnecting";
  await vi.advanceTimersByTimeAsync(0);
  expect(ports.dictate).not.toHaveBeenCalled();
});

it("disables Compose while final speech is arriving", () => {
  const { state } = menu();
  Object.assign(state, { compose: "finishing" });
  native.events.get("click")?.();
  expect(native.rows.find((row) => row.label === "Finishing Compose…")?.enabled).toBe(false);
});

it("a Dictate chord sits in the menu's key column; fn rides the words in brackets", () => {
  vi.stubGlobal("process", { ...process, platform: "darwin" });
  const { state } = menu();
  expect(native.rows.find((row) => row.label === "Start dictation (fn)")?.accelerator).toBe(
    undefined,
  );

  state.keys = {
    ...DEFAULT_KEYS,
    dictate: { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] },
  };
  native.events.get("right-click")?.();
  const dictation = native.rows.find((row) => row.label === "Start dictation");
  expect(dictation?.accelerator).toBe("Alt+Shift+D");
  expect(dictation?.registerAccelerator).toBe(false);
});
