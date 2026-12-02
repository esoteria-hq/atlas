// The shelves that stay rows (FIX-SPEC-AREAS 6; round 6's Marketing and Operations rows, carried
// over, A-R22): `Going out` and `Open` draw nothing until their reads answer (RULINGS-AREAS S-5),
// then each row as round 6 drew it.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { goingOutOf, OpenRows, openOrder } from "../../src/renderer/app/work/board/OpenRows";
import { card, cardNeed } from "./work-fixtures";
import { draw, emptyReads } from "./board-fixtures";

const ITEMS = [
  {
    id: "a",
    what: "Contract back from Dana",
    whose: "other" as const,
    who: "Dana",
    look_again: "Friday",
  },
  { id: "b", what: "Send the deck", whose: "user" as const, look_again: "tomorrow", mine: true },
];

describe("Operations' Open (needs Vivek, V33)", () => {
  it("draws nothing until the engine sends open items", () => {
    const reads = emptyReads("operations");
    expect(boardShelves(reads).open).toEqual([]);
    const { container } = draw(<OpenRows items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("puts the user's own promises first", () => {
    expect(openOrder(ITEMS).map((i) => i.id)).toEqual(["b", "a"]);
    const reads = emptyReads("operations", { open: ITEMS });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const rows = within(screen.getByRole("region", { name: "Open" })).getAllByRole("button");
    expect(rows.map((r) => r.getAttribute("aria-label"))).toEqual([
      "Send the deck",
      "Contract back from Dana",
    ]);
    expect(rows[1]).toHaveTextContent("Dana's move · Atlas looks again Friday");
  });
});

describe("Marketing's Going out (needs Vivek, V29)", () => {
  it("draws nothing with nothing filed under marketing", () => {
    const need = cardNeed(card("c1"));
    expect(goingOutOf([need], "marketing")).toEqual([]);
    expect(boardShelves(emptyReads("marketing", { going: [need] })).goingOut).toHaveLength(1);
    expect(boardShelves(emptyReads("marketing")).goingOut).toEqual([]);
  });

  it("takes only the cards the engine files under marketing, by date", () => {
    const filed = cardNeed(card("c1", { area: "marketing" } as never));
    const other = cardNeed(card("c2", { area: "sales" } as never));
    expect(goingOutOf([other, filed], "marketing").map((n) => n.key)).toEqual(["card:c1"]);
    const reads = emptyReads("marketing", { going: [filed] });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    expect(
      within(screen.getByRole("region", { name: "Going out" })).getAllByRole("button"),
    ).toHaveLength(1);
  });
});
