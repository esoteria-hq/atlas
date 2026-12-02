// A board shelf (FIX-SPEC-AREAS A-R15): one row of tiles, `All N` only when more exist, `Fewer`
// folds them back, a shelf that goes elsewhere goes there, and nothing is drawn when it is empty.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { BoardAreaContext, FOLDS_KEY } from "../../src/renderer/app/work/board/board-folds";
import { Shelf } from "../../src/renderer/app/work/board/Shelf";
import { BoardTile } from "../../src/renderer/app/work/board/Tile";
import { tracksOf } from "../../src/renderer/lib/use-columns";
import { createNavigator } from "../../src/renderer/store/nav";
import { draw } from "./board-fixtures";

const items = (n: number) => Array.from({ length: n }, (_, i) => `t${i + 1}`);

const shelf = (n: number, all?: () => void) => (
  <Shelf
    id="test"
    label="Campaigns"
    count
    items={items(n)}
    keyOf={(t) => t}
    {...(all ? { all } : {})}
  >
    {(t) => (
      <BoardTile tile="test" id={t} label={t}>
        {t}
      </BoardTile>
    )}
  </Shelf>
);

const tiles = () =>
  screen.queryAllByRole("button").filter((b) => /^t\d+$/.test(b.getAttribute("aria-label") ?? ""));

describe("a shelf", () => {
  it("draws nothing when it is empty: no label, no line", () => {
    const { container } = draw(shelf(0));
    expect(container).toBeEmptyDOMElement();
  });

  it("draws one row and no All when everything fits", () => {
    draw(shelf(3));
    expect(tiles()).toHaveLength(3);
    expect(screen.queryByRole("button", { name: /^All/ })).toBeNull();
    const region = screen.getByRole("region", { name: "Campaigns" });
    expect(within(region).getByText("3")).toBeVisible();
  });

  it("draws one row of four where layout is unknown, then All N, and Fewer folds it", async () => {
    const user = userEvent.setup();
    draw(shelf(7));
    expect(tiles()).toHaveLength(4);
    await user.click(screen.getByRole("button", { name: "All 7" }));
    expect(tiles()).toHaveLength(7);
    await user.click(screen.getByRole("button", { name: "Fewer" }));
    expect(tiles()).toHaveLength(4);
  });

  it("goes where they are all listed when its All says so", async () => {
    const user = userEvent.setup();
    let went = 0;
    draw(shelf(6, () => (went += 1)));
    await user.click(screen.getByRole("button", { name: /All 6/ }));
    expect(went).toBe(1);
    expect(tiles()).toHaveLength(4);
  });

  it("each tile is one roving button with no key inside it", () => {
    draw(shelf(2), { navigator: createNavigator() });
    for (const tile of tiles()) {
      expect(tile).toHaveAttribute("data-roving");
      expect(tile.querySelector("button")).toBeNull();
    }
  });

  it("counts a grid's tracks", () => {
    expect(tracksOf("200px 200px 200px")).toBe(3);
    expect(tracksOf("repeat(4, 200px)")).toBe(1);
    expect(tracksOf("")).toBe(0);
    expect(tracksOf("none")).toBe(0);
  });

  it("folds to its label and count from the label, kept per area (A-R64)", async () => {
    const user = userEvent.setup();
    const inArea = (area: string) => <BoardAreaContext value={area}>{shelf(3)}</BoardAreaContext>;
    const { redraw, client } = draw(inArea("sales"));
    const label = screen.getByRole("button", { name: "Campaigns" });
    expect(label).toHaveAttribute("aria-expanded", "true");
    await user.click(label);
    expect(label).toHaveAttribute("aria-expanded", "false");
    expect(tiles()).toHaveLength(0);
    const region = screen.getByRole("region", { name: "Campaigns" });
    expect(within(region).getByText("3")).toBeVisible();
    expect(client.getQueryData(FOLDS_KEY)).toEqual({ "sales:test": true });
    // The same shelf on another area keeps its own fold.
    redraw(inArea("finance"));
    expect(tiles()).toHaveLength(3);
    redraw(inArea("sales"));
    expect(tiles()).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    expect(tiles()).toHaveLength(3);
  });
});
