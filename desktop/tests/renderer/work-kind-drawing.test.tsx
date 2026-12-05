// A start's kind mark, restated (FIX-SPEC-VISUAL V-R27, V-R28; RULINGS-AREAS S-43). This file
// pinned the twelve family 1 drawings at 96 by 64; the rework retired them from the product, and
// the same pins now hold the mark that replaced them: one glyph from the app's own icon set for
// every starter kind, at 22 px (the set's `l`, DESIGN-ROUND-START-TILES 2.2; was 28), in ink, never
// coloured, hidden from a screen reader. Fable's
// condition still holds: a mark is never shown without its title; only the start tile draws one.
import { readFileSync } from "node:fs";
import { globSync } from "node:fs";
import { join, sep } from "node:path";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AREAS } from "../../src/renderer/app/work/areas";
import { KIND_MARK_PX, KindMark } from "../../src/renderer/app/work/KindMark";

/** V-R27's table: each starter kind's glyph from the icon set. */
const GLYPH: Record<string, string> = {
  people: "people",
  outreach: "mail",
  deals: "trend",
  calls: "phone",
  plans: "flag",
  // Restated (7.3): Content, Cash and Books wore rail glyphs (pen, finance, book); now doc, trend
  // and list, the fallback for a start with no glyph of its own.
  content: "doc",
  reads: "eye",
  cash: "trend",
  books: "list",
  spend: "card",
  time: "cal",
  work: "list",
};

describe("the kind marks", () => {
  it("are twelve, one glyph of the icon set for every kind an area's starters are of", () => {
    const kinds = AREAS.flatMap((area) => area.kinds);
    expect([...new Set(kinds.map((kind) => kind.id))].sort()).toEqual(Object.keys(GLYPH).sort());
    for (const kind of kinds) expect(kind.mark).toBe(GLYPH[kind.id]);
  });

  it.each(Object.entries(GLYPH))("draws %s's glyph at 22 px in ink, no colour", (_, glyph) => {
    const { container } = render(<KindMark mark={glyph as never} />);
    const mark = container.querySelector("[data-kind-mark]");
    expect(mark).toHaveAttribute("aria-hidden", "true");
    // C5, restated: was 28 px (`size-7`); now 22.
    expect(mark).toHaveClass("text-ink");
    expect(mark).not.toHaveClass("size-7");
    expect(KIND_MARK_PX).toBe(22);
    const svg = mark?.querySelector("svg");
    expect(svg).toHaveAttribute("data-icon", glyph);
    expect(svg).toHaveAttribute("width", "22");
    expect(svg).toHaveAttribute("height", "22");
    expect(svg).toHaveAttribute("viewBox", "0 0 24 24");
    expect(`${mark?.getAttribute("class")} ${svg?.getAttribute("class")}`).not.toMatch(
      /cobalt|oxblood|plum|grow|save|red|green/,
    );
  });
});

describe("a mark is never shown without its title (Fable's condition)", () => {
  const RENDERER = join(__dirname, "..", "..", "src", "renderer");
  const uses = (pattern: RegExp, but: string) =>
    globSync("**/*.{ts,tsx}", { cwd: RENDERER })
      .map((file) => file.split(sep).join("/"))
      .filter((file) => file !== but && pattern.test(readFileSync(join(RENDERER, file), "utf8")))
      .sort();

  it("is drawn by the start tile alone, which always prints the title beside it", () => {
    expect(uses(/<KindMark\b/, "app/work/KindMark.tsx")).toEqual(["app/work/StarterTile.tsx"]);
    // The retired drawings are drawn nowhere in the start gallery.
    expect(uses(/components\/kind-drawings"/, "components/kind-drawings.tsx")).not.toContain(
      "app/work/StarterTile.tsx",
    );
    const tile = readFileSync(join(RENDERER, "app/work/StarterTile.tsx"), "utf8");
    // The title is printed unconditionally in the same button as the mark.
    expect(tile).toMatch(/\{starter\.title\}\s*<\/span>/);
  });

  it("ships no family 1 drawing anywhere: the file is gone and nothing names it (M-6)", () => {
    expect(globSync("components/kind-drawings.*", { cwd: RENDERER })).toEqual([]);
    expect(uses(/kind-drawings|\bKind(Drawing|Art)\b/, "")).toEqual([]);
  });
});
