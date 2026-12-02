// A cover's edge at rest (REVIEW-FINAL): a cover is paper on the page's paper, so its hairline was
// too faint to read as a tile's edge; it wears the card's own line. A picture keeps the hairline;
// a picture that failed is a cover and wears a cover's edge. The li's clip margin lets the cell draw
// its edge, its raise and the keyboard's outline on all four sides (DESIGN-ROUND-START-TILES 7.5).
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

it("draws a cover's edge with the card's own line, a picture's with the hairline", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Plan.pptx", kind: "office" });
  publish(engine, { name: "Wide.png", kind: "image" });
  await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const cell = (name: string) =>
    tiles()
      .find((tile) => tile.getAttribute("aria-label")?.startsWith(name))
      ?.querySelector("[data-tile-cell]");
  expect(cell("Plan.pptx")).toHaveClass("shadow-(--shadow-card)");
  expect(cell("Wide.png")).toHaveClass("shadow-(--shadow-line)");
});

it("rings a white picture's cell inside on all four sides at rest, in the line token (V-R24)", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Open pipeline by account.png", kind: "image" });
  await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  const cell = tiles()[0]?.querySelector("[data-tile-cell]");
  const ring = cell?.querySelector("[data-picture-ring]");
  expect(ring).toHaveClass("absolute", "inset-0", "shadow-[inset_0_0_0_1px_var(--color-hair-2)]");
  expect(ring).toHaveAttribute("aria-hidden", "true");
});

it("gives a piece's li a clip margin beside its content-visibility, so its edge, raise and outline draw whole (7.5, ruling 1)", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Plan.pptx", kind: "office" });
  publish(engine, { name: "Wide.png", kind: "image" });
  await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  for (const tile of tiles()) {
    const li = tile.closest("li");
    expect(li).toHaveClass("[content-visibility:auto]", "[overflow-clip-margin:8px]");
  }
  // A picture whose bytes fail is a cover and wears a cover's edge, by classes alone.
  const picture = tiles().find((tile) => tile.getAttribute("aria-label")?.startsWith("Wide.png"));
  const cell = picture?.querySelector("[data-tile-cell]");
  expect(cell).toHaveClass("group/cell", "has-[[data-cover]]:shadow-(--shadow-card)");
  expect(cell?.querySelector("[data-picture-ring]")).toHaveClass(
    "group-has-[[data-cover]]/cell:hidden",
  );
});

/** Files whose `[content-visibility:auto]` needs no clip margin, with the reason. */
const CONTAINED_AS_IS: Record<string, string> = {
  "meeting/TranscriptTab.tsx": "a line of words: it draws nothing outside its own box",
};

it("holds every content-visibility under app/ to a clip margin or a step-out when raised (7.5, ruling 1)", () => {
  const APP = join(__dirname, "..", "..", "src", "renderer", "app");
  const strings = globSync("**/*.{ts,tsx}", { cwd: APP }).flatMap((file) =>
    [
      ...readFileSync(join(APP, file), "utf8").matchAll(
        /"[^"\n]*\[content-visibility:auto\][^"\n]*"/g,
      ),
    ].map((match) => ({ file, text: match[0] })),
  );
  console.log(`content-visibility strings read: ${strings.length}`);
  expect(strings.length).toBeGreaterThan(0);
  const bare = strings.filter(
    ({ file, text }) =>
      !Object.hasOwn(CONTAINED_AS_IS, file) &&
      !text.includes("[overflow-clip-margin:") &&
      !readFileSync(join(APP, file), "utf8").includes("[content-visibility:visible]"),
  );
  expect(bare).toEqual([]);
});
