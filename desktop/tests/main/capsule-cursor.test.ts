import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { electron, EXTERNAL, made, screens, WORK_AREA } from "./fake-capsule-electron";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

const listen = { kind: "listening", mode: "dictate", app: "Mail" } as const;
const ask = { kind: "listening", mode: "ask", canPoint: true } as const;
const dock = { x: 420, y: 786, width: 600, height: 114 };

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

describe("the listening capsule at the pointer", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    screens.areas = [WORK_AREA, EXTERNAL];
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    screens.areas = [];
  });

  it("holds the press location through front window discovery and docks for a decision", async () => {
    const pointer = vi.spyOn(electron.screen, "getCursorScreenPoint");
    const { capsule, window } = await start();
    pointer.mockReturnValue({ x: 1850, y: 600 });
    capsule.show({ ...listen, bead: true });
    const initial = window.bounds;
    expect(initial.x + initial.width / 2).toBe(700);
    expect(initial.y + 40).toBe(418);
    capsule.frontWindow(EXTERNAL);
    capsule.show(listen);
    capsule.fitHeight(114);
    expect(window.bounds).toEqual(initial);
    expect(window.focusable).toBe(false);
    capsule.show({ kind: "writing", stage: "review", id: "take", app: "Mail", text: "Tomorrow." });
    expect(window.bounds).toEqual({ x: 2100, y: 966, width: 600, height: 114 });
    expect(window.sent.at(-1)).toMatchObject({ sheetTallest: 560 });
    expect(pointer).toHaveBeenCalledTimes(1);
  });

  it.each([
    [0, 25],
    [1439, 25],
    [0, 899],
    [1439, 899],
    [1440, 25],
    [3359, 1079],
  ])("keeps Ask Atlas on the starting display and clear of the pointer at %i,%i", async (x, y) => {
    vi.spyOn(electron.screen, "getCursorScreenPoint").mockReturnValue({ x, y });
    const { capsule, window } = await start();
    capsule.show(ask);
    const box = window.bounds;
    const area = x >= EXTERNAL.x ? EXTERNAL : WORK_AREA;
    expect(box.x).toBeGreaterThanOrEqual(area.x);
    expect(box.y).toBeGreaterThanOrEqual(area.y);
    expect(box.x + box.width).toBeLessThanOrEqual(area.x + area.width);
    expect(box.y + box.height).toBeLessThanOrEqual(area.y + area.height);
    expect(Math.abs(box.x + box.width / 2 - x)).toBeLessThanOrEqual(180);
    const top = box.y + 40;
    expect(top >= y + 18 || top + 36 <= y - 18).toBe(true);
  });

  it("forgets a cancelled press, then docks on release even after the pointer moves", async () => {
    const pointer = vi.spyOn(electron.screen, "getCursorScreenPoint");
    const { capsule, window } = await start();
    capsule.show(ask);
    capsule.show({ kind: "hidden", closing: "fast" });
    capsule.pressOver();
    pointer.mockReturnValue({ x: 2200, y: 500 });
    capsule.pressOpen();
    capsule.show(ask);
    expect(window.bounds.x + window.bounds.width / 2).toBe(2200);
    pointer.mockReturnValue({ x: 700, y: 300 });
    capsule.show({ kind: "working", mode: "ask", going: false, line: null });
    expect(window.bounds).toEqual({ x: 2100, y: 966, width: 600, height: 114 });
    capsule.show({ kind: "answer", text: "Yes.", line: null, insertable: false });
    expect(window.bounds.x).toBe(2100);
  });

  it.each(["linux", "win32"])("keeps the usual dock on %s", async (platform) => {
    const { capsule, window } = await start(platform);
    capsule.show(listen);
    expect(window.bounds).toEqual(dock);
  });

  it("leaves the teaching prompt and follow-up sheet at the dock", async () => {
    const { capsule, window } = await start();
    capsule.show({ ...ask, teach: "hold" });
    expect(window.bounds).toEqual(dock);
    capsule.show({ ...ask, under: "Previous answer" });
    expect(window.bounds).toEqual(dock);
  });
});
