// A list tile: the sheet's first 3 rows by 3 columns as its peek, its row count, no read before
// near view.
import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ListTile, peekOf } from "../../src/renderer/app/work/board/ListTile";
import { ReadTile } from "../../src/renderer/app/work/board/ReadTile";
import { piecesFrom } from "../../src/renderer/app/make";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { whenSaid } from "../../src/renderer/app/work/board/when";
import { createNavigator } from "../../src/renderer/store/nav";
import userEvent from "@testing-library/user-event";
import {
  campaign,
  doc,
  draw,
  emptyReads,
  everDrawn,
  fakeSources,
  file,
  holding,
  NOW,
  must,
} from "./board-fixtures";

const ROWS = [
  ["Company", "Head of sales", "Hiring", "Stage"],
  ["Contoso", "D. Ortiz", "6 SDRs", "B"],
  ["Fabrikam", "P. Shah", "3 SDRs", "A"],
  ["Globex", "T. Okafor", "2 SDRs", "C"],
];

const piece = () => must(piecesFrom([file("sheet-1", "NY fintech.xlsx", "chat-c1")], [])[0]);

afterEach(() => vi.unstubAllGlobals());

describe("a list tile", () => {
  it("peeks at three rows by three columns, the first row medium", async () => {
    const { sources } = fakeSources({ "sheet-1": ROWS });
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources,
    });
    await waitFor(() =>
      expect(container.querySelectorAll("[data-list-peek] > span")).toHaveLength(9),
    );
    const cells = [...container.querySelectorAll("[data-list-peek] > span")].map(
      (c) => c.textContent,
    );
    expect(cells).toEqual([
      "Company",
      "Head of sales",
      "Hiring",
      "Contoso",
      "D. Ortiz",
      "6 SDRs",
      "Fabrikam",
      "P. Shah",
      "3 SDRs",
    ]);
    expect(container.querySelector("[data-list-peek] > span")).toHaveClass("font-medium");
    expect(screen.getByRole("button", { name: "NY fintech, 4 rows" })).toBeVisible();
    expect(peekOf(ROWS)).toHaveLength(3);
  });

  it("says N+ rows when the sheet was cut", async () => {
    const { sources } = fakeSources({ "sheet-1": ROWS }, true);
    draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, { sources });
    expect(await screen.findByRole("button", { name: "NY fintech, 4+ rows" })).toBeVisible();
  });

  it("reads nothing before it is near view", async () => {
    const observed: Element[] = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        observe(el: Element) {
          observed.push(el);
        }
        disconnect() {}
      },
    );
    const { sources, asked } = fakeSources({ "sheet-1": ROWS });
    draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, { sources });
    await waitFor(() => expect(observed).toHaveLength(1));
    expect(asked.filter((a) => a.startsWith("fileSheets"))).toEqual([]);
    expect(screen.getByRole("button", { name: "NY fintech" })).toBeVisible();
    expect(document.querySelector("[data-tile-waiting]")).not.toBeNull();
    expect(document.querySelector("[data-cover-glyph]")).toBeNull();
  });
});

describe("a list tile's waiting room is the peek's inset, empty and still", () => {});

describe("a list tile while its read is unanswered", () => {
  it("is its title over an empty room, then its peek and count, and never its glyph", async () => {
    const held = holding("fileSheets");
    const glyph = everDrawn(document.body, "[data-cover-glyph]");
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources: held.sources,
    });
    await waitFor(() => expect(held.asked).toContain("fileSheets:sheet-1"));
    const tile = screen.getByRole("button", { name: "NY fintech" });
    expect(container.querySelectorAll("[data-tile-waiting]")).toHaveLength(1);
    for (const part of ["[data-cover]", "[data-cover-glyph]", "[data-peek]", "[data-meta]"])
      expect(container.querySelector(part)).toBeNull();
    expect(tile).not.toHaveTextContent("rows");
    expect(tile).not.toHaveTextContent(
      whenSaid(must(piece().versions[0]).created_at * 1000, NOW, undefined),
    );
    held.release({ sheets: [{ name: "Sheet 1", rows: ROWS, truncated: false }] });
    expect(await screen.findByRole("button", { name: "NY fintech, 4 rows" })).toBeVisible();
    expect(container.querySelector("[data-list-peek]")).not.toBeNull();
    expect(container.querySelector("[data-tile-waiting]")).toBeNull();
    expect(glyph()).toBe(false);
  });

  it.each([
    [
      "answered with no rows",
      (held: ReturnType<typeof holding>) =>
        held.release({ sheets: [{ name: "Sheet 1", rows: [], truncated: false }] }),
    ],
    ["refused", (held: ReturnType<typeof holding>) => held.refuse(new Error("unreadable"))],
  ])("is Make's cover with its glyph and age only once %s", async (_, answer) => {
    const held = holding("fileSheets");
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources: held.sources,
    });
    await waitFor(() => expect(held.asked).toContain("fileSheets:sheet-1"));
    expect(container.querySelector("[data-cover]")).toBeNull();
    answer(held);
    await waitFor(() => expect(container.querySelector("[data-cover-glyph]")).not.toBeNull());
    const cover = must(container.querySelector("[data-cover]"));
    expect(cover).toHaveTextContent(
      whenSaid(must(piece().versions[0]).created_at * 1000, NOW, undefined),
    );
    expect(container.querySelector("[data-tile-waiting]")).toBeNull();
  });
});

describe("a .csv", () => {
  // The engine keeps a .csv as text: Make's gallery leaves it out, the board makes its piece.
  const face = file("csv-1", "Contoso finance team.csv", "chat-c1", {
    kind: "text",
    area: "sales",
  });

  it("published in a campaign's chat, is in Lists on Sales and not in Reads", () => {
    const shelves = boardShelves(
      emptyReads("sales", {
        campaigns: [campaign("c1")],
        files: [file("xlsx", "Leads.xlsx", "chat-c1", { area: "sales" }), face],
        documents: [doc("csv-doc", { session: "chat-c1", area: "sales", file: "csv-1" })],
      }),
    );
    expect(shelves.lists.map((p) => [p.id, p.kind]).sort()).toEqual([
      ["csv-1", "sheet"],
      ["xlsx", "sheet"],
    ]);
    expect(shelves.reads).toEqual([]);
    expect(shelves.made).toEqual([]);
  });
  it("opens as the file opens today: its document when it has one, else its chat", async () => {
    const user = userEvent.setup();
    for (const [documents, to] of [
      [
        [doc("cash-doc", { session: "chat-f", area: "finance", file: "cash" })],
        { section: "documents", id: "cash-doc" },
      ],
      [[], { section: "session", id: "chat-f" }],
    ] as const) {
      const navigator = createNavigator();
      const reads = emptyReads("finance", {
        files: [file("cash", "Cash by week.csv", "chat-f", { area: "finance", kind: "text" })],
        documents,
      });
      const { unmount } = draw(
        <BoardView
          reads={reads}
          shelves={boardShelves(reads)}
          offline={false}
          arrived={new Set()}
        />,
        { navigator },
      );
      await user.click(await screen.findByRole("button", { name: /^Cash by week/ }));
      expect(navigator.$nav.get()).toMatchObject(to);
      unmount();
    }
  });
});

describe("a read tile", () => {
  it("is Make's cover when the document has no lines of its own", () => {
    const { container } = draw(
      <ReadTile doc={doc("d1", { line: "", points: [] })} now={NOW} onOpen={() => {}} />,
    );
    expect(container.querySelector("[data-cover]")).not.toBeNull();
    expect(container.querySelector("[data-peek]")).toBeNull();
    expect(screen.getByRole("button", { name: "Read d1, unread" })).toHaveTextContent("New");
  });
});

describe("a read's peek (fix round 13)", () => {
  it("wraps its line to fill the inset, with no ellipsis on it, then its points", () => {
    const long =
      "Globex cut its entry price by 20% and added a free tier for teams under ten, which will pull small accounts our way this quarter.";
    const { container } = draw(
      <ReadTile
        doc={doc("d1", { line: long, points: ["One", "Two"] })}
        now={NOW}
        onOpen={() => {}}
      />,
    );
    const lines = [...container.querySelectorAll("[data-read-line]")];
    expect(lines.map((l) => l.textContent)).toEqual([long, "One", "Two"]);
    expect(lines[0]?.className).not.toMatch(/line-clamp|truncate/);
  });
});
