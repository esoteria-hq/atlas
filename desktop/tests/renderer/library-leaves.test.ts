// What a piece's leaves say, from its own words, and how pieces stand in rows.
import { describe, expect, it } from "vitest";
import {
  briefLeaves,
  inRows,
  type Leaf,
  leafAt,
  leavesOf,
  ROWS,
  rowLeaves,
} from "../../src/renderer/app/make/shelf/leaves";

const said = (leaf: Leaf | undefined) =>
  leaf?.as === "words" ? leaf.lines.map((line) => `${line.as}: ${line.words}`) : [];

describe("a piece's leaves", () => {
  it("are a deck's slides, one each, without its notes, a wordless slide keeping its place", () => {
    const leaves = leavesOf(
      "<!-- Slide number: 1 -->\n# Ship it\nIn March\n\n### Notes:\nSay hello\n<!-- Slide number: 2 -->\n![](a.png)\n<!-- Slide number: 3 -->\n# Risks\n- Legal",
      "Launch.pptx",
    );
    expect(leaves.map(said)).toEqual([
      ["title: Ship it", "text: In March"],
      [],
      ["title: Risks", "item: Legal"],
    ]);
  });

  it("are a document's pages, and a heading is never left at the foot of one", () => {
    const long = "A sentence that takes up its share of a page. ".repeat(12);
    const leaves = leavesOf(`# Terms\n\n${long}\n\n${long}\n\n## Data\n\n${long}`, "Terms.docx");
    expect(leaves.length).toBeGreaterThan(1);
    expect(said(leaves[0])[0]).toBe("title: Terms");
    for (const leaf of leaves) expect(said(leaf).at(-1)).not.toMatch(/^head:/);
  });

  it("are a sheet's rows a screen at a time, each under the sheet's own headings", () => {
    const rows = Array.from({ length: ROWS + 3 }, (_, i) => [`Week ${i + 1}`, String(i)]);
    const leaves = rowLeaves([[["Week", "In"], ...rows]]);
    expect(leaves).toHaveLength(2);
    expect(leaves[1]).toMatchObject({ head: ["Week", "In"], rows: rows.slice(ROWS) });
  });

  it("keep code as it is written, and are none where there are no words", () => {
    expect(said(leavesOf('{\n  "a": 1\n}', "schema.json")[0])).toEqual([
      "code: {",
      'code:   "a": 1',
      "code: }",
    ]);
    expect(leavesOf("  \n\n", "empty.md")).toEqual([]);
  });

  it("are a brief's one line with its points, then its sections as pages", () => {
    const leaves = briefLeaves(
      "Two renewals",
      ["Call Priya"],
      [
        { label: "Money", lines: ["$12,000 waits"] },
        { label: "Empty", lines: [] },
      ],
    );
    expect(leaves.map(said)).toEqual([
      ["title: Two renewals", "item: Call Priya"],
      ["head: Money", "text: $12,000 waits"],
    ]);
  });
});

it("puts the leaf under the hand up, from one edge to the other", () => {
  expect([0, 0.49, 0.5, 0.99, 1, -0.1].map((x) => leafAt(x, 2))).toEqual([0, 0, 1, 1, 1, 0]);
});

it("fills rows in order, each next piece in the shortest, so the newest stand first", () => {
  expect(inRows([1, 2, 3, 4, 5], 2, (n) => (n === 1 ? 3 : 1))).toEqual([
    [1, 5],
    [2, 3, 4],
  ]);
  expect(inRows([1], 3, () => 1)).toEqual([[1]]);
});
