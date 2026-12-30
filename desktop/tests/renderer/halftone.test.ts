// The pictures the app prints in dots.
import { describe, expect, it } from "vitest";
import { halftone } from "../../src/renderer/app/make/halftone";

const count = (d: string) => d.split("M").length - 1;

describe("a picture printed in dots", () => {
  it("prints nothing on bare paper and one size of dot on an even tone", () => {
    expect(halftone(40, 40, 4, () => 0)).toEqual([]);
    const even = halftone(40, 40, 4, () => 1);
    expect(even).toHaveLength(1);
    expect(count(even[0]?.d ?? "")).toBeGreaterThan(80);
  });

  it("prints bigger dots where it is darker", () => {
    const dots = halftone(100, 20, 4, (x) => x / 100);
    const middle = (d: string) => {
      const across = [...d.matchAll(/M([\d.]+) /g)].map((dot) => Number(dot[1]));
      return across.reduce((sum, x) => sum + x, 0) / across.length;
    };
    const widths = dots.map((one) => one.width);
    expect(widths).toEqual([...widths].sort((a, b) => a - b));
    expect(middle(dots.at(-1)?.d ?? "")).toBeGreaterThan(middle(dots[0]?.d ?? ""));
  });
});
