// A cover is clean and readable at rest: a two-tone paper band with kind and version, title and
// metadata below, and never dumps raw file text.
import { waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverGlyph, PieceTile, piecesFrom } from "../../src/renderer/app/make";
import { draw, file, holding, must, NOW } from "./board-fixtures";

const pieceOf = (name: string, id = "f1") => must(piecesFrom([file(id, name, "chat-m")], [])[0]);

afterEach(() => vi.unstubAllGlobals());

describe("two-tone paper covers", () => {
  it("shows a version badge on the band when a piece has multiple versions", () => {
    const piece = must(
      piecesFrom(
        [
          file("f2", "Launch.pptx", "chat-m", { created_at: Math.floor(NOW / 1000) - 30 }),
          file("f1", "Launch.pptx", "chat-m", { created_at: Math.floor(NOW / 1000) - 90 }),
        ],
        [],
      )[0],
    );
    const { container } = draw(
      <PieceTile piece={piece} now={NOW} showSize={false} onOpen={() => {}} />,
    );
    expect(container.querySelector("[data-version-badge]")).toHaveTextContent("v2");
  });
  it("marks a picture's room as waiting until its bytes come, then fills full-bleed with an integrated paper footer", async () => {
    const held = holding("fileBytes");
    const { container } = draw(
      <PieceTile piece={pieceOf("Ad.png", "p1")} now={NOW} showSize={false} onOpen={() => {}} />,
      { sources: held.sources },
    );
    await waitFor(() => expect(held.asked).toContain("fileBytes:p1"));
    expect(container.querySelector("[data-tile-waiting]")).not.toBeNull();
    held.release(new Uint8Array([1, 2, 3]));
    await waitFor(() => expect(container.querySelector("[data-tile-waiting]")).toBeNull());
    const img = must(container.querySelector("[data-piece-picture]"));
    expect(img).toHaveClass("object-cover");
    const caption = must(container.querySelector("[data-tile-caption]"));
    expect(caption).toHaveTextContent("Ad");
    expect(caption).toHaveTextContent("Picture");
  });
});

describe("CoverGlyph for shared board tiles", () => {
  const TABLE = [
    ["document", "doc"],
    ["sheet", "grid"],
    ["deck", "computer"],
    ["picture", "camera"],
    ["canvas", "dashboard"],
    ["video", "play"],
    ["other", "file"],
    ["list", "people"],
  ] as const;

  for (const [kind, glyph] of TABLE)
    it(`draws ${glyph} for a ${kind} at 22 px in ink-3`, () => {
      const { container } = draw(<CoverGlyph kind={kind} />);
      const mark = must(container.querySelector("[data-cover-mark]"));
      expect(mark).toHaveAttribute("data-cover-glyph", glyph);
      expect(mark).toHaveAttribute("data-tile-visual");
      expect(mark).toHaveClass("text-ink-3");
      const svgs = container.querySelectorAll("svg");
      expect(svgs).toHaveLength(1);
      expect(svgs[0]).toHaveAttribute("data-icon", glyph);
      expect(svgs[0]).toHaveAttribute("width", "22");
    });
});
