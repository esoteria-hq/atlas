// Each area's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9, A-R23): its shelves in its own order, an
// area with nothing on its board draws nothing, and `useBoardHolds` says whether any tile is drawn.
import { describe, expect, it } from "vitest";
import {
  boardHolds,
  type BoardReads,
  boardShelves,
  BoardView,
  SHELF_ORDER,
} from "../../src/renderer/app/work/board";
import { AreaBoard } from "../../src/renderer/app/work/board/AreaBoard";
import type { AreaId } from "../../src/renderer/app/work/areas";
import { connector } from "./work-fixtures";
import {
  campaign,
  chat as areaChat,
  doc,
  draw,
  emptyReads,
  file,
  meeting,
  page,
  shelvesDrawn,
} from "./board-fixtures";

const ON = (id: string, shelf: string) => connector(id, id, shelf);

/** Reads that feed every shelf `areaId` can draw today. */
function fullReads(areaId: AreaId): BoardReads {
  const chat = `chat-${areaId}`;
  const here = { area: areaId };
  return emptyReads(areaId, {
    chats: [areaChat(chat), areaChat(`${chat}-2`)],
    working: new Set([chat]),
    campaigns: [campaign("c1")],
    files: [
      file("sheet", "Leads.xlsx", areaId === "sales" ? "chat-c1" : chat, here),
      file("deck", "Pitch.pptx", areaId === "sales" ? "chat-c1" : `${chat}-2`, here),
    ],
    documents: [
      doc("d1", { session: chat, ...here }),
      doc("brief", { kind: "pre", forDate: "2026-11-13" }),
    ],
    pages: [
      page("people/dana-ortiz.md", { waiting_on_user: true }),
      page("companies/wingtip.md", { tab: "vendors" }),
    ],
    connected: [ON("hubspot-mk", "outreach"), ON("stripe", "finance")],
    money: {
      realized: false,
      figures: [{ book: "grow", currency: "USD", amount_cents: 4_200_000 }],
    },
    meetings: [meeting("m1", 16)],
  });
}

const ORDER: Record<string, string[]> = {
  sales: ["today", "underWay", "campaigns", "lists", "people", "made", "reads"],
  marketing: ["underWay", "made", "reads", "channels"],
  finance: ["underWay", "money", "moneyApps", "made", "reads"],
  operations: ["underWay", "today", "vendors", "made", "reads"],
};

describe("the board's shelves", () => {
  it("holds each area's order as the steward set it (S-9)", () => {
    expect(SHELF_ORDER).toEqual({
      sales: [
        "today",
        "underWay",
        "routines",
        "campaigns",
        "lists",
        "people",
        "deals",
        "made",
        "reads",
      ],
      marketing: ["underWay", "routines", "made", "goingOut", "reads", "channels"],
      finance: ["underWay", "routines", "money", "moneyApps", "made", "reads"],
      operations: ["underWay", "routines", "today", "open", "vendors", "made", "reads"],
    });
  });

  for (const id of ["sales", "marketing", "finance", "operations"] as const)
    it(`draws ${id}'s shelves in its order`, () => {
      const reads = fullReads(id);
      const { container } = draw(
        <BoardView
          reads={reads}
          shelves={boardShelves(reads)}
          offline={false}
          arrived={new Set()}
        />,
      );
      expect(shelvesDrawn(container)).toEqual(ORDER[id]);
    });

  it("draws nothing at all for an area with nothing on its board", () => {
    const { container } = draw(
      <BoardView
        reads={emptyReads("finance")}
        shelves={boardShelves(emptyReads("finance"))}
        offline={false}
        arrived={new Set()}
      />,
    );
    expect(container.querySelectorAll("[data-shelf]")).toHaveLength(0);
    expect(container.querySelector("[data-board-tile]")).toBeNull();
  });

  it("exports AreaBoard and useBoardHolds for the page", async () => {
    const board = await import("../../src/renderer/app/work/board");
    expect(board.AreaBoard).toBe(AreaBoard);
    expect(typeof board.useBoardHolds).toBe("function");
  });
});

describe("Sales' Reads (S-23)", () => {
  it("comes last on Sales when it holds something", () => {
    const reads = emptyReads("sales", {
      campaigns: [campaign("c1")],
      files: [file("deck", "Pitch.pptx", "chat-c1", { area: "sales" })],
      documents: [doc("call", { session: "chat-c1", area: "sales" })],
    });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    expect(shelvesDrawn(container)).toEqual(["campaigns", "made", "reads"]);
  });

  it("is not drawn on Sales when it holds nothing", () => {
    const reads = { ...fullReads("sales"), documents: [] };
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    expect(boardShelves(reads).reads).toEqual([]);
    expect(shelvesDrawn(container)).not.toContain("reads");
  });
});

describe("useBoardHolds (A-R23)", () => {
  it("is false when every shelf is empty", () => {
    for (const id of ["sales", "marketing", "finance", "operations"] as const)
      expect(boardHolds(emptyReads(id))).toBe(false);
  });

  it("is true with one tile", () => {
    expect(
      boardHolds(
        emptyReads("marketing", {
          documents: [doc("d1", { session: "chat-m", area: "marketing" })],
        }),
      ),
    ).toBe(true);
  });

  it("is false for a tile only another area draws", () => {
    // A campaign is Sales' alone; Marketing has no campaign shelf.
    expect(boardHolds(emptyReads("marketing", { campaigns: [campaign("c1")] }))).toBe(false);
  });
});

describe("tile shapes (E-1)", () => {
  it("draws face tiles at a fixed 128 px and peek tiles in Make's 4:3 cell", () => {
    const reads = fullReads("operations");
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const cell = (kind: string) =>
      container.querySelector(`[data-board-tile=${kind}] [data-tile-cell]`);
    for (const kind of ["running", "meeting", "person"]) expect(cell(kind)).toHaveClass("h-32");
    expect(cell("read")).toHaveClass("aspect-[4/3]");
    expect(cell("read")).not.toHaveClass("h-32");
  });
});

describe("Marketing's Channels (A-R38)", () => {
  it("is led by the marketing apps offered when none is connected", () => {
    const reads = emptyReads("marketing", {
      notConnected: [
        connector("instantly", "Instantly", "outreach", "off"),
        connector("lemlist", "Lemlist", "outreach", "off"),
        connector("ramp", "Ramp", "finance", "off"),
      ],
    });
    expect(boardShelves(reads).channels.map((a) => a.id)).toEqual(["instantly", "lemlist"]);
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const tiles = container.querySelectorAll("[data-shelf=channels] [data-board-tile]");
    expect([...tiles].map((t) => t.getAttribute("data-board-tile"))).toEqual([
      "connect",
      "connect",
    ]);
  });

  it("draws only the connected ones once one is connected", () => {
    const reads = emptyReads("marketing", {
      connected: [connector("instantly", "Instantly", "outreach")],
      notConnected: [connector("canva", "Canva", "outreach", "off")],
    });
    expect(boardShelves(reads).channels.map((a) => a.id)).toEqual(["instantly"]);
  });
});
