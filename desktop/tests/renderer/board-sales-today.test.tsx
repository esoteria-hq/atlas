// Sales' `Today` (A-R25): today's meetings with at least one prospect or client from the Rolodex,
// in the page's right column, never on the board; a meeting with neither is not drawn; with none,
// nothing.
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { withPipeline } from "../../src/renderer/app/work/board/board-data";
import { draw, emptyReads, meeting, page, shelvesDrawn } from "./board-fixtures";

const PAGES = [
  page("people/dana-ortiz.md", { tab: "prospects", emails: ["dana@contoso.example"] }),
  page("people/sam-lee.md", { tab: "clients" }),
  page("people/ana-ruiz.md", { tab: "vendors" }),
];

describe("Sales' Today", () => {
  it("draws a meeting with a prospect, by name or address, and not one with neither", () => {
    const meetings = [
      meeting("pitch", 16, { attendees: ["dana@contoso.example", "jordan@acme.example"] }),
      meeting("vendor", 17, { attendees: ["Ana Ruiz"] }),
      meeting("client", 18, { attendees: ["Sam Lee"] }),
    ];
    const reads = emptyReads("sales", { meetings, pages: PAGES });
    expect(boardShelves(reads).today.map((m) => m.id)).toEqual(["pitch", "client"]);
    expect(withPipeline(meetings[1] ?? meeting("x", 1), PAGES)).toBe(false);
  });

  it("is the page's right column's, never a shelf of Sales' board", () => {
    const reads = emptyReads("sales", {
      meetings: [meeting("pitch", 16, { attendees: ["Dana Ortiz"] })],
      pages: [...PAGES, page("people/tom-okafor.md", { waiting_on_user: true })],
    });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    expect(shelvesDrawn(container)).not.toContain("today");
  });

  it("draws no shelf with no such meeting", () => {
    const reads = emptyReads("sales", {
      meetings: [meeting("vendor", 17, { attendees: ["Ana Ruiz"] })],
      pages: PAGES,
    });
    expect(boardShelves(reads).today).toEqual([]);
    expect(boardShelves(emptyReads("sales", { meetings: [], pages: PAGES })).today).toEqual([]);
  });

  it("keeps Operations' Today as every meeting of the day", () => {
    const reads = emptyReads("operations", {
      meetings: [meeting("vendor", 17, { attendees: ["Ana Ruiz"] })],
      pages: PAGES,
    });
    expect(boardShelves(reads).today.map((m) => m.id)).toEqual(["vendor"]);
  });
});
