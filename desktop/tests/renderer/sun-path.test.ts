// Where Atlas stands over a page as its sun, through a day.
import { describe, expect, it } from "vitest";
import {
  nightAt,
  sunAt,
  sunOverHead,
  sunOverHome,
} from "../../src/renderer/components/orb/sun-path";

describe("the sun", () => {
  it("rises on the left, stands highest at midday and sets on the right", () => {
    const [dawn, noon, dusk] = [sunAt(6), sunAt(12.5), sunAt(19)];
    expect(dawn.x).toBeLessThan(noon.x);
    expect(noon.x).toBeLessThan(dusk.x);
    expect(noon.up).toBeCloseTo(1);
    expect(dawn.up).toBeCloseTo(0);
    expect(dusk.up).toBeCloseTo(0);
  });

  it("is below the horizon at night, and meets itself at dawn", () => {
    expect(sunAt(23).up).toBeLessThan(0);
    expect(sunAt(3).up).toBeLessThan(0);
    expect(sunAt(5.999).x).toBeCloseTo(sunAt(6).x, 2);
    expect(sunAt(19.001).x).toBeCloseTo(sunAt(19).x, 2);
  });
});

describe("the sun over Home, where Atlas stands", () => {
  // Home as it is wide, in the smallest window, and tall.
  const VIEWS = [
    { width: 1_200, horizon: 470, words: 172 },
    { width: 608, horizon: 330, words: 190 },
    { width: 1_680, horizon: 760, words: 380 },
  ];

  it("never stands behind the land or out of the window, at any minute", () => {
    for (const view of VIEWS)
      for (let minute = 0; minute < 24 * 60; minute += 5) {
        const { x, y } = sunOverHome(sunAt(minute / 60), view);
        expect(x).toBeGreaterThanOrEqual(44);
        expect(x).toBeLessThanOrEqual(view.width - 44);
        expect(y).toBeGreaterThanOrEqual(44);
        expect(y).toBeLessThanOrEqual(view.horizon * 0.62 + 0.01);
      }
  });

  it("never stands on the hour", () => {
    const [view] = VIEWS;
    if (!view) return;
    for (let minute = 0; minute < 24 * 60; minute += 5) {
      const { x, y } = sunOverHome(sunAt(minute / 60), view);
      if (Math.abs(y - view.words + 12) < 84)
        expect(Math.abs(x - view.width / 2)).toBeGreaterThanOrEqual(250);
    }
  });

  it("never stands on the things to ask, at any minute", () => {
    // Where they are under the hour, and half how wide: with the small clock, two of them, three.
    const pages = [
      { width: 960, horizon: 490, words: 112, down: 129, half: 340 },
      { width: 768, horizon: 378, words: 112, down: 129, half: 246 },
      { width: 1_200, horizon: 690, words: 172, down: 169, half: 340 },
    ];
    for (const { down, half, ...page } of pages)
      for (let minute = 0; minute < 24 * 60; minute += 5) {
        const { x, y } = sunOverHome(sunAt(minute / 60), page);
        const over = y + 27 > page.words + down && y - 27 < page.words + down + 42;
        if (over) expect(Math.abs(x - page.width / 2)).toBeGreaterThanOrEqual(half + 27);
      }
  });

  it("goes from left to right with the day, highest at midday", () => {
    for (const view of VIEWS) {
      const [morning, noon, evening] = [8, 12.5, 17].map((hour) => sunOverHome(sunAt(hour), view));
      expect(morning?.x).toBeLessThan(view.width / 2);
      expect(evening?.x).toBeGreaterThan(view.width / 2);
      expect(noon?.y).toBeLessThanOrEqual(Math.min(morning?.y ?? 0, evening?.y ?? 0));
    }
  });
});

describe("the sun over a page's head", () => {
  it("stands clear of the title and of the page's own keys, at any hour", () => {
    for (const [width, title, keys] of [
      [1_200, 260, 900],
      [900, 300, 640],
      [1_680, 180, 1_680],
    ] as const)
      for (let hour = 0; hour < 24; hour += 0.5) {
        const { x, y } = sunOverHead(sunAt(hour), { width, title, keys });
        expect(x - 19).toBeGreaterThan(title);
        expect(x + 19).toBeLessThan(keys);
        expect(y).toBeGreaterThan(19);
      }
  });
});

describe("night", () => {
  it("comes and goes without a jump, midnight included", () => {
    for (let minute = 0; minute < 24 * 60; minute++)
      expect(Math.abs(nightAt(minute / 60) - nightAt(((minute + 1) / 60) % 24))).toBeLessThan(0.02);
    expect(nightAt(12)).toBe(0);
    expect(nightAt(23)).toBe(1);
    expect(nightAt(2)).toBe(1);
  });
});
