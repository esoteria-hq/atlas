// `Made` (RULINGS-AREAS S-3): a piece the engine says is this area's is drawn with Make's own tile;
// one another area holds is not; a sheet goes to `Lists`, never both; on Sales a campaign's chat
// counts as Sales' when the engine names no area.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { createNavigator } from "../../src/renderer/store/nav";
import { campaign, doc, draw, emptyReads, file, NOW } from "./board-fixtures";

// A campaign's chat, which the engine places in Sales.
const SALES = { area: "sales" as const };

describe("Made", () => {
  it("draws a piece the engine says is this area's, as Make's own tile", () => {
    const reads = emptyReads("marketing", {
      files: [
        file("deck", "Launch deck.pptx", "chat-m", { area: "marketing" }),
        file("other", "Plan.pptx", "chat-x", { area: "sales" }),
      ],
    });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const made = container.querySelectorAll("[data-shelf=made] [data-piece]");
    expect([...made].map((tile) => tile.getAttribute("data-piece"))).toEqual(["deck"]);
  });

  it("leaves out a piece another area holds", () => {
    const files = [file("deck", "Launch deck.pptx", "chat-m", { area: "marketing" })];
    const finance = emptyReads("finance", {
      files,
    });
    expect(boardShelves(finance).made).toEqual([]);
  });

  it("puts a sheet in Lists and never in Made", () => {
    const reads = emptyReads("sales", {
      campaigns: [campaign("c1")],
      files: [
        file("sheet", "Leads.xlsx", "chat-c1", SALES),
        file("deck", "Pitch.pptx", "chat-c1", SALES),
      ],
    });
    const shelves = boardShelves(reads);
    expect(shelves.lists.map((p) => p.id)).toEqual(["sheet"]);
    expect(shelves.made.map((p) => p.id)).toEqual(["deck"]);
  });

  it("puts a sheet on Finance in Made as one List tile, with or without a row, never in Reads (S-23)", () => {
    for (const documents of [
      [],
      [doc("cash-doc", { session: "chat-f", area: "finance", file: "cash" })],
    ]) {
      const reads = emptyReads("finance", {
        files: [file("cash", "Cash.xlsx", "chat-f", { area: "finance" })],
        documents,
      });
      const shelves = boardShelves(reads);
      expect(shelves.made.map((p) => [p.id, p.kind])).toEqual([["cash", "sheet"]]);
      expect(shelves.lists).toEqual([]);
      expect(shelves.reads).toEqual([]);
      const { container, unmount } = draw(
        <BoardView reads={reads} shelves={shelves} offline={false} arrived={new Set()} />,
      );
      expect(container.querySelectorAll("[data-shelf=made] [data-board-tile=list]")).toHaveLength(
        1,
      );
      expect(container.querySelector("[data-shelf=lists]")).toBeNull();
      expect(container.querySelector("[data-shelf=reads]")).toBeNull();
      unmount();
    }
  });

  it("opens a piece as Make opens it", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const reads = emptyReads("marketing", {
      files: [file("deck", "Launch deck.pptx", "chat-m", { area: "marketing" })],
    });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
      { navigator },
    );
    await user.click(screen.getByRole("button", { name: /^Launch deck.pptx/ }));
    expect(navigator.$nav.get()).toMatchObject({ section: "make", view: { piece: "deck" } });
  });
  it("draws a written document with no document row in Made, once, as a cover (S-22)", () => {
    const reads = emptyReads("marketing", {
      files: [
        file("pic", "Banner.png", "chat-m", { area: "marketing" }),
        file("plan", "Launch plan.doc.md", "chat-m", { area: "marketing" }),
        file("notes", "Call notes.md", "chat-m", { area: "marketing", kind: "markdown" }),
      ],
    });
    const shelves = boardShelves(reads);
    expect(shelves.made.map((p) => p.id).sort()).toEqual(["notes", "pic", "plan"]);
    expect(shelves.made.find((p) => p.id === "notes")?.kind).toBe("document");
    expect(shelves.reads).toEqual([]);
  });

  it("puts no id in two shelves", () => {
    const reads = emptyReads("marketing", {
      files: [
        file("pic", "Banner.png", "chat-m", { area: "marketing" }),
        file("deck", "Launch deck.pptx", "chat-m", { area: "marketing" }),
        file("plan", "Launch plan.doc.md", "chat-m", { area: "marketing" }),
        file("brief", "Brief.doc.md", "chat-m", { area: "marketing" }),
        file("sheet", "Leads.xlsx", "chat-m", { area: "marketing" }),
      ],
      documents: [
        doc("deck-doc", { session: "chat-m", area: "marketing", file: "deck" }),
        doc("plan-doc", { session: "chat-m", area: "marketing", file: "plan" }),
        doc("sheet-doc", { session: "chat-m", area: "marketing", file: "sheet" }),
        doc("loose", { session: "chat-m", area: "marketing" }),
      ],
    });
    const shelves = boardShelves(reads);
    const ids = [
      ...shelves.lists.flatMap((p) => p.versions.map((f) => f.id)),
      ...shelves.made.flatMap((p) => p.versions.map((f) => f.id)),
      ...shelves.reads.map((d) => d.file ?? d.id),
    ];
    expect(new Set(ids).size).toBe(ids.length);
    expect(shelves.made.map((p) => p.id).sort()).toEqual(["brief", "deck", "pic", "sheet"]);
    // Marketing draws no `Lists`: its sheet is a List tile among the pieces, its row left out (S-23).
    expect(shelves.lists).toEqual([]);
    expect(shelves.reads.map((d) => d.id).sort()).toEqual(["loose", "plan-doc"]);
  });

  it("shows a deck the engine also lists as a document once, in Made", () => {
    const reads = emptyReads("finance", {
      files: [file("deck", "Cash view.pptx", "chat-f", { area: "finance" })],
      documents: [
        doc("deck-doc", { session: "chat-f", area: "finance", file: "deck" }),
        doc("read", { session: "chat-f", area: "finance" }),
      ],
    });
    const shelves = boardShelves(reads);
    expect(shelves.made.map((p) => p.id)).toEqual(["deck"]);
    expect(shelves.reads.map((d) => d.id)).toEqual(["read"]);
  });

  it("shows a campaign's sheet once, in Lists, even when it is listed as a document", () => {
    const reads = emptyReads("sales", {
      campaigns: [campaign("c1")],
      files: [file("sheet", "Leads.xlsx", "chat-c1", SALES)],
      documents: [doc("sheet-doc", { session: "chat-c1", file: "sheet", ...SALES })],
    });
    expect(boardShelves(reads).lists.map((p) => p.id)).toEqual(["sheet"]);
  });

  it("draws a picture whose bytes cannot be read as Make's cover, never an empty cell (F3, E-3)", async () => {
    const reads = emptyReads("sales", {
      campaigns: [campaign("c1")],
      files: [file("pic", "Globex renewal banner.png", "chat-c1", SALES)],
    });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    await waitFor(() =>
      expect(container.querySelector("[data-shelf=made] [data-cover]")).not.toBeNull(),
    );
    expect(container.querySelector("[data-shelf=made]")).toHaveTextContent("Globex renewal banner");
  });

  it("puts pictures first, then the newest (A-R37)", () => {
    const reads = emptyReads("marketing", {
      files: [
        file("deck-new", "Launch deck.pptx", "chat-m", {
          area: "marketing",
          created_at: NOW / 1000 - 60,
        }),
        file("pic-old", "Banner.png", "chat-m", {
          area: "marketing",
          created_at: NOW / 1000 - 86_400,
        }),
        file("pic-new", "Ad.png", "chat-m", { area: "marketing", created_at: NOW / 1000 - 3_600 }),
      ],
    });
    expect(boardShelves(reads).made.map((p) => p.id)).toEqual(["pic-new", "pic-old", "deck-new"]);
  });
});
