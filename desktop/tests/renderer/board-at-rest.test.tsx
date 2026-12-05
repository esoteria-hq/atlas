// Nothing hover-only (FIX-SPEC-VISUAL V-R3, V-R8): on every board tile, what its raised caption says
// is also in its accessible description, focus raises it as hover does, and the tile holds a visual
// (`data-tile-visual`) at rest.
import { fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { type BoardReads, boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { connector } from "./work-fixtures";
import {
  campaign,
  doc,
  draw,
  emptyReads,
  file,
  meeting,
  must,
  openDeal,
  page,
  started,
} from "./board-fixtures";

const READS: BoardReads[] = [
  emptyReads("sales", {
    campaigns: [campaign("c1")],
    files: [file("sheet", "Leads.xlsx", "chat-c1"), file("deck", "Pitch.pptx", "chat-c1")],
    pages: [
      page("people/dana-ortiz.md", {
        waiting_on_user: true,
        open_deal: openDeal(9_000),
      }),
    ],
    meetings: [meeting("m1", 22, { attendees: ["Dana Ortiz"] })],
    documents: [doc("call", { session: "chat-c1", from: "Call with Contoso" })],
  }),
  emptyReads("finance", {
    started: [started("s", "finance", "chat-f")],
    working: new Set(["chat-f"]),
    money: {
      realized: false,
      figures: [{ book: "grow", currency: "USD", amount_cents: 1_200_000 }],
    },
    connected: [{ ...connector("stripe", "Stripe", "finance"), found: "38 subscriptions" }],
    notConnected: [],
  }),
  emptyReads("marketing", {
    started: [started("m", "marketing", "chat-m")],
    files: [file("deck", "Launch.pptx", "chat-m")],
  }),
  emptyReads("operations", {
    pages: [page("companies/wingtip.md", { tab: "vendors", title: null, company_name: null })],
  }),
];

describe("every board tile at rest", () => {
  for (const reads of READS)
    it(`on ${reads.area.id}: holds a visual, and says its raised caption in its description`, async () => {
      const { container, unmount } = draw(
        <BoardView
          reads={reads}
          shelves={boardShelves(reads)}
          offline={false}
          arrived={new Set()}
        />,
      );
      // At rest means every read has answered: a tile waiting on one holds only its title (M-21).
      await waitFor(() => expect(container.querySelector("[data-tile-waiting]")).toBeNull());
      // A table's rows are rows, not tiles: Sales' Deals has its own test.
      const tiles = [...container.querySelectorAll<HTMLElement>("[data-shelf] li")].filter(
        (li) => !li.closest("[data-shelf-table]"),
      );
      expect(tiles.length).toBeGreaterThan(0);
      for (const tile of tiles) {
        const button = must(tile.querySelector<HTMLElement>("[data-roving]"));
        expect(
          tile.querySelector("[data-tile-visual]"),
          button.getAttribute("aria-label") ?? "",
        ).not.toBeNull();
        fireEvent.focus(button);
        const caption = tile.querySelector("[data-tile-caption]")?.textContent?.trim() ?? "";
        if (caption && !tile.querySelector("[data-piece]")) {
          const said = `${button.getAttribute("aria-label") ?? ""} ${button.getAttribute("aria-description") ?? ""}`;
          for (const part of caption.split(" · "))
            expect(said, `${button.getAttribute("aria-label")}: ${part}`).toContain(part.trim());
        }
        fireEvent.blur(button);
      }
      unmount();
    });
});
