// The picture of an offscreen page (src/main/picture-shot.ts): never an older frame, never one with
// a square missing, and with no trace of the marks that prove it.
import { beforeEach, expect, it, vi } from "vitest";
import { shotOf } from "../../src/main/picture-shot";

const WIDTH = 64;
const HEIGHT = 32;
type Frame = (x: number, y: number) => number;

const made = vi.hoisted((): { pixels: Buffer } => ({ pixels: Buffer.alloc(0) }));
vi.mock("electron", () => ({
  nativeImage: {
    createFromBitmap: (pixels: Buffer) => {
      made.pixels = pixels;
      return "the picture";
    },
  },
}));

/** What the page shows, each pixel its own grey, so one from elsewhere is found out. */
const whole: Frame = (x, y) => 60 + ((x * 3 + y * 7) % 100);
const missing =
  (left: number): Frame =>
  (x, y) =>
    x >= left && x < left + 8 && y > 10 && y < 20 ? 0 : whole(x, y);

const bitmap = (frame: Frame) => {
  const pixels = Buffer.alloc(WIDTH * HEIGHT * 4, 255);
  for (let y = 0; y < HEIGHT; y += 1)
    for (let x = 0; x < WIDTH; x += 1)
      pixels.fill(frame(x, y), (y * WIDTH + x) * 4, (y * WIDTH + x) * 4 + 3);
  return pixels;
};

/** `frame` with the bars a mark in this corner draws. */
const wearing =
  (corner: number, frame: Frame): Frame =>
  (x, y) => {
    const [left, top] = [corner % 2 ? WIDTH - 16 : 0, corner > 1 ? HEIGHT - 8 : 0];
    const inside = x >= left && x < left + 16 && y >= top && y < top + 8;
    return inside ? (Math.floor((x - left) / 4) % 2 ? 255 : 0) : frame(x, y);
  };

/** A page whose captures give these frames in turn. */
const pageOf = (frames: Frame[]) => {
  const ran: string[] = [];
  let at = 0;
  const page = {
    executeJavaScript: async (script: string) => void ran.push(script),
    capturePage: async () => {
      const pixels = bitmap(frames[Math.min(at, frames.length - 1)] as Frame);
      at += 1;
      return { toBitmap: () => pixels, getSize: () => ({ width: WIDTH, height: HEIGHT }) };
    },
  };
  return { page: page as never, ran, taken: () => at };
};

beforeEach(() => {
  made.pixels = Buffer.alloc(0);
});

it("keeps what two shots agree on, with neither mark left in it", async () => {
  const { page, ran, taken } = pageOf([wearing(0, whole), wearing(1, whole)]);
  expect(await shotOf(page)).toBe("the picture");
  expect(made.pixels.equals(bitmap(whole))).toBe(true);
  expect(taken()).toBe(2);
  // The mark is off the page before its parts are looked for.
  expect(ran.at(-1)).toMatch(/^document\.getElementById\("atlas-shot-mark"\)\?\.remove\(\)$/);
});

it("waits for a frame drawn since, whatever older ones come first", async () => {
  const half: Frame = (_, y) => (y < 16 ? 90 : 20);
  const blank: Frame = () => 30;
  const frames = [half, half, blank, wearing(0, whole), wearing(0, whole), wearing(1, whole)];
  await shotOf(pageOf(frames).page);
  expect(made.pixels.equals(bitmap(whole))).toBe(true);
});

it.each([
  ["the first", [missing(20), whole, whole]],
  ["the second", [whole, missing(20), whole]],
  ["two, each elsewhere", [missing(20), missing(40), whole, whole]],
])("leaves out a shot with a square missing: %s", async (_, shown) => {
  await shotOf(pageOf(shown.map((frame, corner) => wearing(corner, frame))).page);
  expect(made.pixels.equals(bitmap(whole))).toBe(true);
});

it("takes a moving page as it last looked, its corner from the shot before", async () => {
  const moving = [1, 2, 3, 4].map(
    (step): Frame =>
      (x, y) =>
        60 + ((x + y * step) % 90),
  );
  const { page, taken } = pageOf(moving.map((frame, corner) => wearing(corner, frame)));
  await shotOf(page);
  const [before, last] = [bitmap(moving[2] as Frame), bitmap(moving[3] as Frame)];
  const corner = ((HEIGHT - 1) * WIDTH + WIDTH - 1) * 4;
  expect(taken()).toBe(4);
  expect(made.pixels[0]).toBe(last[0]);
  expect(made.pixels[corner]).toBe(before[corner]);
});
