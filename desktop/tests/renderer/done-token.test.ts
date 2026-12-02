// R105: the brand retires green (esoteria-brand v5); done is the brand's done treatment, ink on
// chalk. One token carries it to the `Sent` pill, an allowed permission's chip and every done mark.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(join(__dirname, "../../src/renderer/app/main-window.css"), "utf8");
const token = (name: string) => css.match(new RegExp(`--${name}:\\s*([^;]+);`))?.[1]?.trim();

describe("the done token", () => {
  it("is ink on chalk, never green", () => {
    expect(token("color-done")).toBe("var(--color-ink)");
    expect(token("color-done-soft")).toBe("var(--color-paper)");
    expect(token("color-paper")).toBe("#f3f2f4");
    expect(css).not.toMatch(/#0f7a47|rgba\(20, 193, 111/i);
  });
});
