// A piece's shown title.
import { expect, it } from "vitest";
import { titleOf } from "../../src/renderer/app/make/pieces";

it.each([
  ["Launch plan demo.doc.md", "Launch plan demo"],
  ["Pipeline.canvas.tsx", "Pipeline"],
  ["Q4 pipeline review demo.pptx", "Q4 pipeline review demo"],
  ["Square demo.png", "Square demo"],
  ["Notes.md", "Notes"],
  ["README", "README"],
  [".doc.md", ".doc.md"],
])("%s reads %s", (name, title) => {
  expect(titleOf(name)).toBe(title);
});
