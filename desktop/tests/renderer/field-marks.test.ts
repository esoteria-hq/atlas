// R122 (RULINGS-R5-VERDICT, W15, with the steward's change 2): two focus marks by kind. A text
// field with focus is raised and wears no outline; a key wears the 2 px ink outline; under more
// contrast and forced colours a focused field takes a real edge.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const read = (path: string) =>
  readFileSync(join(__dirname, "../../src/renderer", path), "utf8").replace(
    /\/\*[\s\S]*?\*\//g,
    "",
  );

describe("two focus marks", () => {
  const css = read("app/main-window.css");
  it("a focused field's frame is raised, with no outline on it or the field", () => {
    expect(css).toMatch(
      /\.field-raise:focus-within\s*\{\s*box-shadow: var\(--shadow-raise\);\s*outline: none;/,
    );
    expect(css).toMatch(
      /\.field-raise :is\(input, textarea, \[contenteditable="true"\]\):focus-visible\s*\{\s*outline: none;/,
    );
  });

  it("under more contrast and forced colours a focused field takes a real edge", () => {
    expect(css).toMatch(
      /@media \(prefers-contrast: more\)\s*\{\s*\.field-raise:focus-within\s*\{\s*outline: 2px solid/,
    );
    expect(css).toMatch(
      /@media \(forced-colors: active\)\s*\{\s*\.field-raise:focus-within\s*\{\s*outline: 2px solid CanvasText/,
    );
  });

  it.each([
    "components/ui/search-field.tsx",
    "components/ask-frame.tsx",
    "app/session/Composer.tsx",
    "app/memory/MemoryOverview.tsx",
  ])("%s's field frame is raised on focus, never outlined", (file) => {
    const source = read(file);
    expect(source).toContain("field-raise");
    expect(source).not.toMatch(/focus-within:(outline|ring)/);
  });

  it("the Atlas line's keys wear the 2 px outline, never 1.5 px", () => {
    expect(read("components/page.tsx")).not.toMatch(/focus-visible:outline-\[1\.5px\]/);
  });
});
