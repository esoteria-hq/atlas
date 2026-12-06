// V-R20 (audit/FIX-SPEC-VISUAL.md): the app's colours reconciled with the brand's in the open.
// Selected text is ink at low strength, never cobalt (cobalt means Grow); and a sheet on Routines
// is drawn by the sheet's tokens (`--radius-sheet`, `--spacing-sheet`).
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(resolve(__dirname, "../src/renderer/app/main-window.css"), "utf8");

it("selects text in ink, not cobalt", () => {
  const selection = /::selection\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
  expect(selection).toContain("var(--color-ink)");
  expect(selection).not.toMatch(/36,\s*64,\s*255|#2440ff|--color-grow/i);
});

const token = (name: string) =>
  new RegExp(`--color-${name}:\\s*([^;]+);`).exec(css)?.[1]?.trim().toLowerCase();

it("draws the quiet fills and Answer in the brand's own neutrals", () => {
  // V-R20: each mapped to the nearest brand neutral.
  expect(token("paper-3")).toBe("#edebf0");
  expect(token("well")).toBe("#e2e0e6");
  expect(token("answer")).toBe("#6e6b76");
});

it("keeps no unused off-palette money shades", () => {
  expect(token("grow-2")).toBeUndefined();
  expect(token("save-2")).toBeUndefined();
});

it("draws Routines' sheets by the sheet's tokens, not its sizes written out", () => {
  const routines = resolve(__dirname, "../src/renderer/app/routines");
  const written = readdirSync(routines).flatMap((file) =>
    (
      readFileSync(resolve(routines, file), "utf8").match(
        /\b(?:rounded-\[14px\]|p[xy]?-\[18px\])/g,
      ) ?? []
    ).map((size) => `${file}: ${size}`),
  );
  expect(written).toEqual([]);
});
