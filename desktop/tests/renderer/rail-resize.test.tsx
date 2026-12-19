// Resizing the left sidebar: width bounds, drag, keyboard adjustment, reset, and persistence.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import {
  clampRailWidth,
  maxRailWidth,
  RAIL_MAIN_MIN,
  RAIL_MAX_WIDTH,
  RAIL_MIN_WIDTH,
  RAIL_WIDTH,
} from "../../src/renderer/store/rail-fold";
import { forgetOnSignOut } from "../../src/renderer/store/sign-out";
import { createUnsent } from "../../src/renderer/store/unsent";

const atlas = window.atlas as AtlasBridge | undefined;

afterEach(() => {
  window.atlas = atlas as AtlasBridge;
  localStorage.clear();
  createUnsent();
  vi.unstubAllGlobals();
});

describe("rail width bounds", () => {
  it("clamps requested widths between the minimum floor and the viewport-aware maximum", () => {
    expect(RAIL_MIN_WIDTH).toBe(180);
    expect(RAIL_WIDTH).toBe(232);
    expect(RAIL_MAX_WIDTH).toBe(420);
    expect(RAIL_MAIN_MIN).toBe(480);

    expect(maxRailWidth(1440)).toBe(420);
    expect(maxRailWidth(840)).toBe(360);
    expect(maxRailWidth(600)).toBe(180);

    expect(clampRailWidth(120, 1440)).toBe(180);
    expect(clampRailWidth(315.6, 1440)).toBe(316);
    expect(clampRailWidth(600, 1440)).toBe(420);
    expect(clampRailWidth(400, 840)).toBe(360);
  });

  it("keeps the saved rail width across sign out", async () => {
    localStorage.setItem("atlas.rail.width", "310");
    const forget = vi.fn(async () => {
      localStorage.clear();
      return [];
    });
    window.atlas = { ...atlas, signIn: { ...atlas?.signIn, forget } } as AtlasBridge;

    await forgetOnSignOut();

    expect(localStorage.getItem("atlas.rail.width")).toBe("310");
  });
});
