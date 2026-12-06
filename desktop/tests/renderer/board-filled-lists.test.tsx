// The lists Atlas fills on Sales' `Lists` (spec story 29): each list from `prospect_list.list` is a
// tile before the sheets Atlas published, saying how full each column it fills is and which it is
// filling now; it opens the list view in the page's place. With no list, or a failed read, `Lists`
// holds the sheets alone. No other area holds them.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { type BoardReads, boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { createNavigator } from "../../src/renderer/store/nav";
import { draw, emptyReads, file, must, REVOPS, REVOPS_ROWS, shelvesDrawn } from "./board-fixtures";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const SHEET = file("sheet-1", "NY fintech.xlsx", "chat-c1", { area: "sales" });

function drawSales(reads: BoardReads, navigator = createNavigator()) {
  return draw(
    <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    { navigator },
  );
}

const tilesOnLists = (container: HTMLElement) =>
  [
    ...must(container.querySelector("[data-shelf=lists]")).querySelectorAll("[data-board-tile]"),
  ].map((tile) => tile.getAttribute("data-board-tile"));

describe("Sales' Lists, with the lists Atlas fills", () => {
  it("leads with each list Atlas fills, saying how full each column it fills is", () => {
    const { container } = drawSales(
      emptyReads("sales", { prospectLists: [REVOPS], files: [SHEET] }),
    );
    expect(tilesOnLists(container)).toEqual(["filled-list", "list"]);
    expect(screen.getByRole("heading", { name: /Lists/ })).toHaveTextContent("2");
    const tile = screen.getByRole("button", { name: "RevOps heads, 3 rows" });
    expect(tile).toHaveAccessibleDescription("Filling in Work email");
    const fills = must(tile.querySelector("[data-list-fills]"));
    expect(fills).toHaveTextContent("Work emailFilling inSignal1 of 3 filled");
    expect(container.querySelectorAll(".dotlight")).toHaveLength(0);
  });

  it("opens the list in the page's place", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    drawSales(emptyReads("sales", { prospectLists: [REVOPS] }), navigator);
    await user.click(screen.getByRole("button", { name: "RevOps heads, 3 rows" }));
    expect(navigator.$nav.get().view).toMatchObject({ list: "pl_revops" });
  });

  it("holds the sheets alone with no list, or before the read answers", () => {
    for (const prospectLists of [[], null]) {
      const { container, unmount } = drawSales(
        emptyReads("sales", { prospectLists, files: [SHEET] }),
      );
      expect(tilesOnLists(container)).toEqual(["list"]);
      unmount();
    }
    const { container } = drawSales(emptyReads("sales", { prospectLists: [] }));
    expect(shelvesDrawn(container)).not.toContain("lists");
  });

  it("is Sales' alone", () => {
    for (const area of ["marketing", "finance", "operations"] as const)
      expect(boardShelves(emptyReads(area, { prospectLists: [REVOPS] })).prospectLists).toEqual([]);
  });
});

describe("a list Atlas fills, in the window", () => {
  function engineWith(lists: "answers" | "fails") {
    const engine = new FakeEngine();
    engine.handlers["prospect_list.list"] = (_params, { answer, refuse }) =>
      lists === "answers"
        ? answer({ lists: [REVOPS] })
        : refuse({ code: -32603, message: "Temporary read failure." });
    engine.handlers["prospect_list.rows"] = (params, { answer }) =>
      answer({ rows: params.list_id === REVOPS.id ? REVOPS_ROWS : [], total: 3 });
    return engine;
  }

  it("opens from Sales' Lists as its sheet, and its × gives the page back", async () => {
    const { user } = await openMainWindow({ engine: engineWith("answers") });
    await railTo(user, "Sales");
    const page = within(await screen.findByRole("region", { name: "Sales" }));
    await user.click(await page.findByRole("button", { name: "RevOps heads, 3 rows" }));
    const sheet = await screen.findByRole("table", { name: "RevOps heads" });
    expect(within(sheet).getByRole("columnheader", { name: /Work email/ })).toHaveTextContent(
      "Filling in",
    );
    expect(screen.queryByRole("region", { name: "Sales" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "RevOps heads, 3 rows" })).toHaveFocus(),
    );
  });

  it("closes on Escape, wherever focus is, and gives its tile focus back", async () => {
    const { user } = await openMainWindow({ engine: engineWith("answers") });
    await railTo(user, "Sales");
    const page = within(await screen.findByRole("region", { name: "Sales" }));
    await user.click(await page.findByRole("button", { name: "RevOps heads, 3 rows" }));
    await screen.findByRole("table", { name: "RevOps heads" });
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "RevOps heads, 3 rows" })).toHaveFocus(),
    );
    expect(screen.queryByRole("table", { name: "RevOps heads" })).toBeNull();
  });

  it("leaves Sales whole when the lists can't be read", async () => {
    const { user } = await openMainWindow({ engine: engineWith("fails") });
    await railTo(user, "Sales");
    expect(await screen.findByRole("region", { name: "Sales" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /RevOps heads/ })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
