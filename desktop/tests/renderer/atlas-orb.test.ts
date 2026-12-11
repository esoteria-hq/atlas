// The one orb engine on a page: one animation frame draws every running orb, each as it would
// alone.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Engine = typeof import("../../src/renderer/components/orb/atlas-orb.js");

const FRAME_MS = 1000 / 60;
const framesIn = (ms: number) => Math.ceil(ms / FRAME_MS);

function fakeCanvas(side: number) {
  const frames: string[][] = [];
  let fill = "";
  const context = {
    clearRect: () => frames.push([]),
    beginPath: () => undefined,
    arc: (x: number, y: number, r: number) =>
      frames.at(-1)?.push(`${x.toFixed(3)},${y.toFixed(3)},${r.toFixed(3)},${fill}`),
    fill: () => undefined,
    set fillStyle(value: string) {
      fill = value;
    },
  };
  const canvas = {
    width: side,
    height: side,
    style: { width: "", height: "" },
    getBoundingClientRect: () => ({ width: side, height: side }),
    getContext: () => context,
  };
  return { canvas: canvas as unknown as HTMLCanvasElement, frames };
}

function fakeScreen() {
  let now = 1000;
  let nextId = 0;
  const waiting = new Map<number, (at: number) => void>();
  const asked = { frames: 0 };
  const settings = { reduce: false, ratio: 1 };
  type Listener = { heard: (e: { matches: boolean }) => void; once: boolean };
  const listeners = new Map<string, Set<Listener>>();
  const matches = (query: string) =>
    query.includes("reduced-motion")
      ? settings.reduce
      : query === `(resolution: ${settings.ratio}dppx)`;
  vi.stubGlobal("performance", { now: () => now });
  vi.stubGlobal("requestAnimationFrame", (callback: (at: number) => void) => {
    asked.frames++;
    waiting.set(++nextId, callback);
    return nextId;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => waiting.delete(id));
  vi.stubGlobal("devicePixelRatio", 1);
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() {
      return matches(query);
    },
    addEventListener: (
      _: string,
      heard: (e: { matches: boolean }) => void,
      options?: { once?: boolean },
    ) => {
      const set = listeners.get(query) ?? new Set();
      set.add({ heard, once: !!options?.once });
      listeners.set(query, set);
    },
  }));
  const fire = (query: string) => {
    for (const listener of [...(listeners.get(query) ?? [])]) {
      if (listener.once) listeners.get(query)?.delete(listener);
      listener.heard({ matches: matches(query) });
    }
  };
  return {
    asked,
    pending: () => waiting.size,
    frame() {
      now += FRAME_MS;
      const due = [...waiting.values()];
      waiting.clear();
      for (const callback of due) callback(now);
    },
    frames(count: number) {
      for (let i = 0; i < count; i++) this.frame();
    },
    reduceMotion(on: boolean) {
      settings.reduce = on;
      fire("(prefers-reduced-motion: reduce)");
    },
    moveToRatio(ratio: number) {
      const old = `(resolution: ${settings.ratio}dppx)`;
      settings.ratio = ratio;
      vi.stubGlobal("devicePixelRatio", ratio);
      fire(old);
    },
  };
}

let screen: ReturnType<typeof fakeScreen>;
let engine: Engine;

beforeEach(async () => {
  screen = fakeScreen();
  vi.resetModules();
  engine = await import("../../src/renderer/components/orb/atlas-orb.js");
});

afterEach(() => vi.unstubAllGlobals());

describe("one ticker for every orb", () => {
  it("draws two orbs from one animation frame", () => {
    const a = fakeCanvas(30);
    const b = fakeCanvas(72);
    engine.createAtlasOrb(a.canvas, { size: 30, state: "working" });
    engine.createAtlasOrb(b.canvas, { size: 72, state: "idle" });

    expect(screen.pending()).toBe(1);
    const before = screen.asked.frames;
    screen.frames(10);

    expect(screen.asked.frames - before).toBe(10);
    expect(a.frames).toHaveLength(10);
    expect(b.frames).toHaveLength(10);
  });

  it("draws each orb exactly as it would draw alone", async () => {
    const alone = fakeCanvas(30);
    engine.createAtlasOrb(alone.canvas, { size: 30, state: "thinking" });
    screen.frames(30);

    screen = fakeScreen();
    vi.resetModules();
    engine = await import("../../src/renderer/components/orb/atlas-orb.js");
    const shared = fakeCanvas(30);
    engine.createAtlasOrb(fakeCanvas(72).canvas, { size: 72, state: "working" });
    engine.createAtlasOrb(shared.canvas, { size: 30, state: "thinking" });
    screen.frames(30);

    expect(shared.frames).toEqual(alone.frames);
  });

  it("asks for no frame once every orb is paused", () => {
    const a = engine.createAtlasOrb(fakeCanvas(30).canvas, { size: 30 });
    const b = engine.createAtlasOrb(fakeCanvas(30).canvas, { size: 30 });
    a.pause();
    expect(screen.pending()).toBe(1);
    b.dispose();
    expect(screen.pending()).toBe(0);
  });
});

describe("settling", () => {
  it("eases the light to rest over about 300 ms, then stops; resume moves it at once", () => {
    const drawn = fakeCanvas(72);
    const orb = engine.createAtlasOrb(drawn.canvas, { size: 72, state: "idle" });
    screen.frames(60);

    orb.settle();
    screen.frames(framesIn(engine.SETTLE_MS) - 1);
    expect(screen.pending()).toBe(1);
    screen.frames(2);
    expect(screen.pending()).toBe(0);

    const still = drawn.frames.length;
    screen.frames(30);
    expect(drawn.frames).toHaveLength(still);

    orb.resume();
    expect(screen.pending()).toBe(1);
    screen.frames(3);
    expect(drawn.frames.length).toBeGreaterThan(still);
  });

  it("slows down instead of halting: each settling frame moves less than the one before", () => {
    const drawn = fakeCanvas(72);
    const orb = engine.createAtlasOrb(drawn.canvas, { size: 72, state: "idle" });
    screen.frames(60);
    orb.settle();
    screen.frames(20);
    const picture = (frame: string[]) =>
      frame.reduce((sum, dot) => {
        const [x = 0, , r = 0] = dot.split(",").map(Number);
        return sum + x * r;
      }, 0);
    const pictures = drawn.frames.slice(-20).map(picture);
    const steps = pictures.slice(1).map((each, i) => Math.abs(each - (pictures[i] ?? each)));
    const [first = 0, middle = 0, last = 0] = [steps[0], steps[10], steps.at(-1)];

    expect(first).toBeGreaterThan(middle);
    expect(middle).toBeGreaterThan(last);
  });

  it("finishes a state's blend before it stops", () => {
    const orb = engine.createAtlasOrb(fakeCanvas(72).canvas, { size: 72, state: "working" });
    screen.frames(10);
    orb.setState("idle");
    orb.settle();
    screen.frames(framesIn(engine.SETTLE_MS) + 1);
    expect(screen.pending()).toBe(1);
    screen.frames(framesIn(engine.BLEND_MS) - framesIn(engine.SETTLE_MS) + 1);
    expect(screen.pending()).toBe(0);
  });
});

describe("Reduce Motion, followed live", () => {
  it("draws one still frame and stops when turned on, and moves again when turned off", () => {
    const drawn = fakeCanvas(30);
    engine.createAtlasOrb(drawn.canvas, { size: 30, state: "thinking" });
    screen.frames(5);

    screen.reduceMotion(true);
    expect(screen.pending()).toBe(0);
    const still = drawn.frames.length;
    screen.frames(10);
    expect(drawn.frames).toHaveLength(still);

    screen.reduceMotion(false);
    expect(screen.pending()).toBe(1);
  });

  it("leaves a paused orb paused when turned off", () => {
    const orb = engine.createAtlasOrb(fakeCanvas(30).canvas, { size: 30 });
    orb.pause();
    screen.reduceMotion(true);
    screen.reduceMotion(false);
    expect(screen.pending()).toBe(0);
  });

  it("starts still when it is already on", () => {
    screen.reduceMotion(true);
    engine.createAtlasOrb(fakeCanvas(30).canvas, { size: 30 });
    expect(screen.pending()).toBe(0);
  });
});

describe("the screen's pixel ratio, followed live", () => {
  it("rebuilds the backing store on a sharper display, and again on the way back", () => {
    const { canvas } = fakeCanvas(30);
    engine.createAtlasOrb(canvas, { size: 30 });
    expect(canvas.width).toBe(30);

    screen.moveToRatio(2);
    expect([canvas.width, canvas.height]).toEqual([60, 60]);

    screen.moveToRatio(1);
    expect(canvas.width).toBe(30);
  });
});

describe("detail level and alerting rotation", () => {
  it("draws the full fine-dot sphere at 48 px when level is full", () => {
    const small = fakeCanvas(48);
    const full = fakeCanvas(48);
    engine.createAtlasOrb(small.canvas, { size: 48, state: "idle" });
    engine.createAtlasOrb(full.canvas, { size: 48, state: "idle", level: "full" });
    screen.frames(2);

    expect(small.frames.at(-1)?.length ?? 0).toBeLessThan(110);
    expect(full.frames.at(-1)?.length ?? 0).toBeGreaterThan(200);
  });

  it("rotates gently in alerting state at both 48 px full and small sizes", () => {
    const full = fakeCanvas(48);
    const small = fakeCanvas(48);
    engine.createAtlasOrb(full.canvas, { size: 48, state: "alerting", level: "full" });
    engine.createAtlasOrb(small.canvas, { size: 48, state: "alerting" });
    // Let the 900 ms gather settle before measuring pure rotation.
    screen.frames(framesIn(1200));
    const fullBefore = full.frames.at(-1) ?? [];
    const smallBefore = small.frames.at(-1) ?? [];

    screen.frames(framesIn(1000));
    const fullAfter = full.frames.at(-1) ?? [];
    const smallAfter = small.frames.at(-1) ?? [];

    const xs = (frame: string[]) =>
      frame.map((dot) => Number(dot.split(",")[0])).sort((a, b) => a - b);
    const shift = (a: number[], b: number[]) =>
      a
        .slice(0, Math.min(a.length, b.length))
        .reduce((sum, v, i) => sum + Math.abs(v - (b[i] ?? v)), 0);

    expect(shift(xs(fullBefore), xs(fullAfter))).toBeGreaterThan(10);
    expect(shift(xs(smallBefore), xs(smallAfter))).toBeGreaterThan(5);
  });

  it("switches ground palette live with setGround, even when paused", () => {
    const drawn = fakeCanvas(72);
    const orb = engine.createAtlasOrb(drawn.canvas, { size: 72, state: "idle", ground: "paper" });
    screen.frames(1);
    expect(drawn.frames.at(-1)?.some((dot) => dot.includes("rgba(18,17,23,"))).toBe(true);

    orb.pause();
    orb.setGround("ink");
    expect(drawn.frames.at(-1)?.some((dot) => dot.includes("rgba(237,235,240,"))).toBe(true);

    orb.setGround("paper");
    expect(drawn.frames.at(-1)?.some((dot) => dot.includes("rgba(18,17,23,"))).toBe(true);
  });

  it("uses Ruling 26 Ice and Ember for Grow and Save alerting on Light-Paper", () => {
    const grow = fakeCanvas(72);
    const save = fakeCanvas(72);
    engine.createAtlasOrb(grow.canvas, {
      size: 72,
      state: "alerting",
      ground: "paper",
      book: "grow",
      still: true,
    });
    engine.createAtlasOrb(save.canvas, {
      size: 72,
      state: "alerting",
      ground: "paper",
      book: "save",
      still: true,
    });
    screen.frames(1);
    expect(grow.frames.at(-1)?.some((dot) => dot.includes("rgba(104,196,255,"))).toBe(true);
    expect(save.frames.at(-1)?.some((dot) => dot.includes("rgba(255,138,61,"))).toBe(true);
  });

  it("keeps void-ground orbs strictly monochrome (sat <= 20) across active states", () => {
    for (const state of ["idle", "listening", "thinking", "working", "alerting"] as const) {
      const drawn = fakeCanvas(22);
      engine.createAtlasOrb(drawn.canvas, {
        size: 22,
        state,
        ground: "void",
        book: "grow",
      });
      screen.frames(5);
      const dots = drawn.frames.at(-1) ?? [];
      expect(dots.length, state).toBeGreaterThan(0);
      for (const dot of dots) {
        const match = /rgba\((\d+),(\d+),(\d+),/.exec(dot);
        expect(match, `${state}: ${dot}`).not.toBeNull();
        const rgb = [Number(match?.[1]), Number(match?.[2]), Number(match?.[3])];
        expect(Math.max(...rgb) - Math.min(...rgb), `${state}: ${dot}`).toBeLessThanOrEqual(20);
      }
    }
  });
});
