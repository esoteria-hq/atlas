// Figure tiles (FIX-SPEC-AREAS 4.2, A-R16): Grow in cobalt, Save in oxblood, each with its book's dot
// and word; a balance in ink with neither; two currencies are two tiles, never added. The three
// balances wait on `finance.picture` (areas ask 6, V34) and draw nothing without it (round 6's
// round 6's Now, carried over).
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { balancesOf, FigureTile, figuresOf } from "../../src/renderer/app/work/board/FigureTile";
import { draw, emptyReads, must } from "./board-fixtures";

const MONEY = {
  realized: false,
  figures: [
    { book: "save" as const, currency: "USD", amount_cents: 2_250_000 },
    { book: "grow" as const, currency: "EUR", amount_cents: 120_000 },
    { book: "grow" as const, currency: "USD", amount_cents: 8_400_000 },
  ],
};

const PICTURE = {
  owed_to_you: 1_250_000,
  due_from_you: 300_000,
  cash: 18_000_000,
  currency: "USD",
  as_of: 1_794_000_000,
};

describe("figure tiles", () => {
  it("are one a book and currency, Grow first, never added across currencies", () => {
    expect(figuresOf(MONEY).map((f) => f.id)).toEqual(["grow:EUR", "grow:USD", "save:USD"]);
  });

  it("draw Grow cobalt and Save oxblood, each with its dot and word", () => {
    const [growEur, grow, save] = figuresOf(MONEY);
    const { container } = draw(
      <>
        <FigureTile figure={must(grow)} onOpen={() => {}} />
        <FigureTile figure={must(save)} onOpen={() => {}} />
        <FigureTile figure={must(growEur)} onOpen={() => {}} />
      </>,
    );
    const figures = [...container.querySelectorAll("[data-figure]")];
    expect(figures[0]).toHaveClass("text-grow");
    expect(figures[0]).toHaveTextContent("$84,000");
    expect(figures[1]).toHaveClass("text-save");
    expect(figures[2]).toHaveTextContent("€1,200");
    expect(container.querySelectorAll(".bg-grow")).toHaveLength(2);
    expect(container.querySelectorAll(".bg-save")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Grow, $84,000" })).toHaveAccessibleDescription(
      "in play",
    );
  });

  it("say realized this month once anything was", () => {
    const [grow] = figuresOf({ ...MONEY, realized: true });
    draw(<FigureTile figure={must(grow)} onOpen={() => {}} />);
    expect(screen.getByRole("button")).toHaveAccessibleDescription("realized this month");
  });
});

describe("the balances (needs Vivek, V34)", () => {
  it("draw nothing until the engine sends the picture", () => {
    expect(balancesOf(null)).toEqual([]);
    const reads = emptyReads("finance");
    expect(boardShelves(reads).money).toEqual([]);
  });

  it("draw owed, due and cash in ink, no book's colour, as of their time", () => {
    const reads = emptyReads("finance", { picture: PICTURE });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const tiles = screen.getAllByRole("button").filter((b) => b.hasAttribute("data-tile-id"));
    expect(tiles.map((b) => b.getAttribute("aria-label"))).toEqual([
      "Owed to you, $12,500",
      "Due from you, $3,000",
      "Cash, $180,000",
    ]);
    expect(tiles[0]?.getAttribute("aria-description")).toMatch(/^as of /);
    expect(container.innerHTML).not.toMatch(/grow|save/);
  });
});

describe("the figure at display size (V-R8)", () => {
  it("is one display step larger, its own text box the drawn thing", () => {
    const [grow] = figuresOf(MONEY);
    const { container } = draw(<FigureTile figure={must(grow)} onOpen={() => {}} />);
    const figure = must(container.querySelector("[data-figure]"));
    expect(figure).toHaveClass("text-hero");
    expect(figure).toHaveAttribute("data-tile-visual");
    expect(figure.tagName).toBe("SPAN");
    expect(figure.parentElement).not.toHaveAttribute("data-tile-visual");
  });
});
