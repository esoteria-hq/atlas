import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { electron, EXTERNAL, made, screens, WORK_AREA } from "./fake-capsule-electron";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

const listen = { kind: "listening", mode: "dictate", app: "Mail" } as const;
const ask = { kind: "listening", mode: "ask", canPoint: true } as const;
const dock = { x: 420, y: 786, width: 600, height: 114 };
const externalDock = { x: 2100, y: 966, width: 600, height: 114 };

async function start(platform = "darwin") {
  const { CapsuleWindow } = await import("../../src/main/capsule");
  const capsule = new CapsuleWindow({ platform });
  capsule.open();
  capsule.rendererReady();
  capsule.pressOpen();
  const window = made.at(-1);
  if (!window) throw new Error("no window");
  return { capsule, window };
}

describe("the listening capsule stays docked at the foot of its display", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    screens.areas = [WORK_AREA, EXTERNAL];
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    screens.areas = [];
  });

  it("docks Dictate at bottom-centre and moves to the front window's display once known", async () => {
    const pointer = vi.spyOn(electron.screen, "getCursorScreenPoint");
    const { capsule, window } = await start();
    pointer.mockReturnValue({ x: 300, y: 200 });
    capsule.show({ ...listen, bead: true });
    expect(window.bounds).toEqual(dock);
    capsule.frontWindow(EXTERNAL);
    expect(window.bounds).toEqual(externalDock);
    capsule.show(listen);
    capsule.fitHeight(114);
    expect(window.bounds).toEqual(externalDock);
    expect(window.focusable).toBe(false);
    capsule.show({ kind: "writing", stage: "review", id: "take", app: "Mail", text: "Tomorrow." });
    expect(window.bounds).toEqual(externalDock);
    expect(window.sent.at(-1)).toMatchObject({ sheetTallest: 560 });
  });

  it.each([
    [0, 25, dock],
    [1439, 25, dock],
    [0, 899, dock],
    [1439, 899, dock],
    [1440, 25, externalDock],
    [3359, 1079, externalDock],
  ])("docks Ask Atlas at the foot of the pointer's display for %i,%i", async (x, y, expected) => {
    vi.spyOn(electron.screen, "getCursorScreenPoint").mockReturnValue({ x, y });
    const { capsule, window } = await start();
    capsule.show(ask);
    expect(window.bounds).toEqual(expected);
  });

  it("opens a new press docked on the pointer's display and stays docked through the answer", async () => {
    const pointer = vi.spyOn(electron.screen, "getCursorScreenPoint");
    const { capsule, window } = await start();
    capsule.show(ask);
    expect(window.bounds).toEqual(dock);
    capsule.show({ kind: "hidden", closing: "fast" });
    capsule.pressOver();
    pointer.mockReturnValue({ x: 2200, y: 500 });
    capsule.pressOpen();
    capsule.show(ask);
    expect(window.bounds).toEqual(externalDock);
    pointer.mockReturnValue({ x: 700, y: 300 });
    capsule.show({ kind: "working", mode: "ask", going: false, line: null });
    expect(window.bounds).toEqual(externalDock);
    capsule.show({ kind: "answer", text: "Yes.", line: null, insertable: false });
    expect(window.bounds).toEqual(externalDock);
  });

  it.each(["darwin", "linux", "win32"])(
    "docks Dictate at bottom-centre on %s",
    async (platform) => {
      const { capsule, window } = await start(platform);
      capsule.show(listen);
      expect(window.bounds).toEqual(dock);
    },
  );

  it("keeps teaching prompts and follow-up sheets at the dock", async () => {
    const { capsule, window } = await start();
    capsule.show({ ...ask, teach: "hold" });
    expect(window.bounds).toEqual(dock);
    capsule.show({ ...ask, under: "Previous answer" });
    expect(window.bounds).toEqual(dock);
  });
});
