// A cover is the thing itself on a tray: its own first words, lines of dots until they are read,
// its name on the line under it, and never raw file text.
import { waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverGlyph, PieceTile, piecesFrom } from "../../src/renderer/app/make";
import { draw, fakeSources, file, holding, must, NOW } from "./board-fixtures";

const pieceOf = (name: string, id = "f1") => must(piecesFrom([file(id, name, "chat-m")], [])[0]);

afterEach(() => vi.unstubAllGlobals());

describe("a piece's cover", () => {
  it("shows a deck as its first slide, its name under it", async () => {
    const { sources } = fakeSources({}, false, {
      f1: "<!-- Slide number: 1 -->\n# Ship it in March\nA launch plan\n\n<!-- Slide number: 2 -->\n# Risks",
    });
    const { container } = draw(
      <PieceTile piece={pieceOf("Launch.pptx")} now={NOW} showSize={false} onOpen={() => {}} />,
      { sources },
    );
    const cover = must(container.querySelector("[data-cover]"));
    expect(cover).toHaveAttribute("data-cover-art", "deck");
    expect(container.querySelector("[data-tile-caption]")).toHaveTextContent("Launch");
    // Until its words are read it holds lines of dots, never its name a second time.
    expect(cover.textContent).toBe("");
    expect(cover.querySelector("[data-text-lines]")).not.toBeNull();
    await waitFor(() => expect(cover).toHaveTextContent("Ship it in MarchA launch plan"));
    expect(cover.querySelector("[data-text-lines]")).toBeNull();
    expect(cover).not.toHaveTextContent(/Slide number|Risks|#/);
  });

  it("shows a version badge when a piece has multiple versions", () => {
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

  it("draws a picture whose bytes cannot be read as a cover, named under it", async () => {
    const { container } = draw(
      <PieceTile
        piece={pieceOf("Globex renewal banner.png", "p1")}
        now={NOW}
        showSize={false}
        onOpen={() => {}}
      />,
    );
    const cover = await waitFor(() => must(container.querySelector("[data-cover]")));
    expect(cover).toHaveAttribute("data-cover-art", "picture");
    expect(container.querySelector("[data-tile-caption]")).toHaveTextContent(
      "Globex renewal banner",
    );
  });

  it("marks a picture's room as waiting until its bytes come, then fills the tray, named under it", async () => {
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
    expect(caption.querySelector("[data-icon=camera]")).not.toBeNull();
  });
});

describe("CoverGlyph for shared board tiles", () => {
  const TABLE = [
    ["document", "doc"],
    ["sheet", "sheet"],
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
