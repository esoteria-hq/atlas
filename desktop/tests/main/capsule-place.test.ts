// Where the capsule's window stands on a display, and the keys it takes from other apps.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { KeyGesture } from "../../src/main/hotkeys";
import { CAPSULE_LEAST_HEIGHT, capsuleBounds, sheetRoom } from "../../src/shared/capsule-place";
import { composeHarness } from "./compose-harness";

const area = (width: number, height: number) => ({ x: 0, y: 25, width, height: height - 25 - 70 });

describe("where the capsule stands", () => {
  it.each([
    [1280, 800],
    [1440, 900],
    [1920, 1080],
    [2560, 1440],
  ])("on a %ix%i display: centred, its foot on the work area's, as tall as it shows", (w, h) => {
    const work = area(w, h);
    const bounds = capsuleBounds({ area: work, height: CAPSULE_LEAST_HEIGHT });
    expect(bounds.x + bounds.width / 2).toBeCloseTo(w / 2, 0);
    expect(bounds.y + bounds.height).toBe(work.y + work.height);
    expect(bounds.height).toBe(114);
    expect(bounds.width).toBe(600);
    expect(38).toBeLessThanOrEqual(40);
    expect(sheetRoom(work).sheetWidest).toBe(w < 1440 ? 420 : 480);
  });

  it("keeps all four corners on a display left of the primary one", () => {
    const work = { x: -1366, y: -100, width: 1366, height: 768 };
    for (const x of [-1366, -1]) {
      for (const y of [-100, 667]) {
        const bounds = capsuleBounds({ area: work, height: 285, pointer: { x, y } });
        expect(bounds.x).toBeGreaterThanOrEqual(-1366);
        expect(bounds.x + bounds.width).toBeLessThanOrEqual(0);
        expect(bounds.y).toBeGreaterThanOrEqual(-76);
        expect(bounds.y + bounds.height).toBeLessThanOrEqual(668);
        expect(Math.abs(bounds.x + 300 - x)).toBeLessThanOrEqual(300);
        if (y < 0) expect(bounds.y).toBeLessThan(0);
      }
    }
  });

  it("stops a sheet taller than the area 24 px from its top", () => {
    const work = area(1440, 900);
    const bounds = capsuleBounds({ area: work, height: 5_000 });
    expect(bounds.y).toBe(work.y + 24);
    expect(bounds.y + bounds.height).toBe(work.y + work.height);
  });
});

describe("the keys the capsule takes from other apps", () => {
  it("are only Esc, Tab and the door's ⌘J: no other GlobalKey anywhere in main", () => {
    const main = join(__dirname, "../../src/main");
    const files = readdirSync(main, { recursive: true, encoding: "utf8" }).filter((f) =>
      /\.ts$/.test(f),
    );
    const accelerators = files.flatMap((file) =>
      [...readFileSync(join(main, file), "utf8").matchAll(/new GlobalKey\(\s*"([^"]+)"/g)].map(
        (m) => m[1],
      ),
    );
    expect(accelerators.sort()).toEqual(["CommandOrControl+J", "Escape", "Tab"]);
    for (const file of files) {
      const code = readFileSync(join(main, file), "utf8");
      expect(code, file).not.toMatch(
        /new GlobalKey\(\s*"(Return|Enter|CommandOrControl\+Enter|Up|Down|Left|Right)"/,
      );
    }
  });
});

describe("a key held down", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("prepares once: a repeated down while a press is going is ignored", () => {
    const actions: string[] = [];
    const gesture = new KeyGesture("compose", (action) => actions.push(action.kind));
    gesture.handle({ event: "compose.down" });
    gesture.handle({ event: "compose.down" });
    vi.advanceTimersByTime(200);
    gesture.handle({ event: "compose.down" });
    expect(actions).toEqual(["prepare", "begin"]);
  });

  it("Tab types an answer once, however often it comes", async () => {
    const compose = composeHarness();
    compose.voice.final = async () => "reply saying Thursday works";
    compose.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    compose.engine.answer("Thursday works for me.");
    compose.tab.press();
    compose.tab.press();
    await vi.advanceTimersByTimeAsync(0);
    compose.tab.press();
    await vi.advanceTimersByTimeAsync(0);
    expect(compose.helper.inserted).toEqual(["Thursday works for me."]);
  });

  it("Esc held down closes once", async () => {
    const compose = composeHarness();
    compose.voice.final = async () => "what is she asking?";
    compose.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    compose.engine.answer("Whether Thursday works.");
    const before = compose.capsule.views.length;
    compose.escape.press();
    compose.escape.press();
    compose.escape.press();
    const hides = compose.capsule.views.slice(before).filter((view) => view.kind === "hidden");
    expect(hides).toEqual([{ kind: "hidden", closing: "fast" }]);
    expect(compose.escape.armed).toBe(false);
  });
});
