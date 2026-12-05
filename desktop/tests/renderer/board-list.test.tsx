// A list tile (FIX-SPEC-AREAS 4.2, A-R13): the sheet's first 3 rows by 3 columns as its peek, its
// row count (`N+ rows` when the sheet was cut), and no read of the sheet before it is near view.
import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ListTile, peekOf } from "../../src/renderer/app/work/board/ListTile";
import { ReadTile } from "../../src/renderer/app/work/board/ReadTile";
import { piecesFrom } from "../../src/renderer/app/make";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { agoOf } from "../../src/renderer/lib/time";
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
import {
  CoverFace,
  PEEK_INSET,
  PeekFace,
  WaitingFace,
} from "../../src/renderer/app/work/board/Tile";

const settled = () => new Promise((done) => setTimeout(done, 20));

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
    // Not near view yet: it waits in its room, with no glyph (M-21).
    expect(document.querySelector("[data-tile-waiting]")).not.toBeNull();
    expect(document.querySelector("[data-cover-glyph]")).toBeNull();
  });

  it("is Make's cover, with no empty peek and no count, once its read answers with no rows (E-3, M-21)", async () => {
    const { sources, asked } = fakeSources({ "sheet-1": [] });
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources,
    });
    await waitFor(() => expect(asked.some((a) => a.startsWith("fileSheets"))).toBe(true));
    await settled();
    expect(container.querySelector("[data-cover]")).not.toBeNull();
    expect(container.querySelector("[data-peek]")).toBeNull();
    expect(screen.getByRole("button", { name: "NY fintech" })).not.toHaveTextContent("rows");
  });
});

/** Whether `el`'s class list holds every class of `constant`. */
const holdsAll = (el: Element | null, constant: string) =>
  !!el && constant.split(" ").every((one) => el.classList.contains(one));

describe("a list tile's waiting room is the peek's inset, empty and still (M-22b)", () => {
  it("draws the title, the meta row's room empty, then the inset with nothing in it", async () => {
    const held = holding("fileSheets");
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources: held.sources,
    });
    await waitFor(() => expect(held.asked).toContain("fileSheets:sheet-1"));
    const rooms = container.querySelectorAll("[data-tile-waiting]");
    expect(rooms).toHaveLength(1);
    const room = must(rooms[0]);
    // The marker sits on the room itself, not on the face (M-21a).
    expect(room.getAttribute("class")).toBe(PEEK_INSET);
    expect(room.childElementCount).toBe(0);
    expect(room.textContent).toBe("");
    expect(room).not.toHaveAttribute("data-tile-visual");
    const meta = must(room.previousElementSibling);
    expect(meta).toHaveAttribute("aria-hidden", "true");
    expect(meta.getAttribute("class")).toBe("mt-1 h-5 flex-none");
    for (const part of ["[data-peek]", "[data-cover-words]", "[data-cover-glyph]", "[data-meta]"])
      expect(container.querySelector(part)).toBeNull();
  });

  it.each([
    ["with rows", { sheets: [{ name: "Sheet 1", rows: ROWS, truncated: false }] }, "[data-peek]"],
    [
      "with no rows",
      { sheets: [{ name: "Sheet 1", rows: [], truncated: false }] },
      "[data-cover-inset]",
    ],
    ["refused", null, "[data-cover-inset]"],
  ] as const)("hands its box to the answer %s: the same constant", async (_, answer, box) => {
    const held = holding("fileSheets");
    const { container } = draw(<ListTile piece={piece()} now={NOW} onOpen={() => {}} />, {
      sources: held.sources,
    });
    await waitFor(() => expect(held.asked).toContain("fileSheets:sheet-1"));
    if (answer) held.release(answer);
    else held.refuse(new Error("unreadable"));
    await waitFor(() => expect(container.querySelector("[data-tile-waiting]")).toBeNull());
    expect(holdsAll(container.querySelector(box), PEEK_INSET)).toBe(true);
  });
});

describe("a list tile while its read is unanswered (M-21)", () => {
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
      agoOf(must(piece().versions[0]).created_at * 1000, new Date(NOW)),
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
      agoOf(must(piece().versions[0]).created_at * 1000, new Date(NOW)),
    );
    expect(container.querySelector("[data-tile-waiting]")).toBeNull();
  });

  it("keeps the title's classes word for word across its three faces", () => {
    const { container } = draw(
      <>
        <WaitingFace title="A" />
        <PeekFace title="B" meta={null}>
          {null}
        </PeekFace>
        <CoverFace title="C" kind="list" />
      </>,
    );
    const titles = ["A", "B", "C"].map((t) => must(screen.getByText(t)).className);
    expect(new Set(titles).size).toBe(1);
    // 9.3 H10: a board title breaks balanced, as a key's does.
    for (const t of ["A", "B", "C"]) expect(screen.getByText(t)).toHaveClass("[text-wrap:balance]");
    expect(container.childElementCount).toBeGreaterThan(0);
  });
});

describe("a .csv (live run F1, S-27 (3))", () => {
  // The engine keeps a .csv as text: Make's gallery leaves it out, the board makes its piece.
  const face = file("csv-1", "Contoso finance team.csv", "chat-c1", {
    kind: "text",
    area: "sales",
  });
  const csv = { id: "csv-1", kind: "sheet" as const, versions: [face], made: null, at: 0 };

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

  it("peeks at three rows by three columns when artifact.sheets returns rows", async () => {
    const { sources } = fakeSources({ "csv-1": ROWS });
    const { container } = draw(<ListTile piece={csv} now={NOW} onOpen={() => {}} />, { sources });
    expect(
      await screen.findByRole("button", { name: "Contoso finance team, 4 rows" }),
    ).toBeVisible();
    await waitFor(() =>
      expect(container.querySelectorAll("[data-list-peek] > span")).toHaveLength(9),
    );
  });

  it("is a cover with the grid mark and its age when artifact.sheets returns none", async () => {
    const { sources, asked } = fakeSources({});
    const { container } = draw(<ListTile piece={csv} now={NOW} onOpen={() => {}} />, { sources });
    await waitFor(() => expect(asked).toContain("fileSheets:csv-1"));
    await settled();
    const cover = must(container.querySelector("[data-cover]"));
    // The list's glyph, `people`: C5, restated from 28 px hanging in the tile to 22 px in ink-3,
    // centred in the peek tile's own inset, under the meta row with its age (2.4).
    const mark = must(cover.querySelector("[data-cover-mark]"));
    expect(mark).toHaveAttribute("data-tile-visual");
    expect(mark).toHaveAttribute("data-cover-glyph", "people");
    expect(mark.querySelector('svg[data-icon="people"]')).toHaveAttribute("width", "22");
    const inset = must(mark.closest("[data-cover-inset]"));
    for (const one of [
      "mt-3",
      "-mb-2",
      "min-h-[72px]",
      "flex-1",
      "rounded-t-md",
      "bg-paper",
      "shadow-(--shadow-line)",
      "items-center",
      "justify-center",
    ])
      expect(inset).toHaveClass(one);
    const meta = must(cover.querySelector("[data-meta]"));
    expect(meta).toHaveClass("mt-1", "h-5");
    expect(meta.compareDocumentPosition(inset) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(cover).toHaveTextContent(agoOf(face.created_at * 1000, new Date(NOW)));
    expect(container.querySelector("[data-peek]")).toBeNull();
    expect(asked.some((a) => a.startsWith("fileText"))).toBe(false);
  });

  it("on Finance, is one List tile in Made, with or without a document row", () => {
    for (const documents of [
      [],
      [doc("cash-doc", { session: "chat-f", area: "finance", file: "cash" })],
    ]) {
      const reads = emptyReads("finance", {
        files: [file("cash", "Cash by week.csv", "chat-f", { area: "finance", kind: "text" })],
        documents,
      });
      const shelves = boardShelves(reads);
      expect(shelves.made.map((p) => [p.id, p.kind])).toEqual([["cash", "sheet"]]);
      expect(shelves.reads).toEqual([]);
      const { container, unmount } = draw(
        <BoardView reads={reads} shelves={shelves} offline={false} arrived={new Set()} />,
      );
      expect(container.querySelectorAll("[data-shelf=made] [data-board-tile=list]")).toHaveLength(
        1,
      );
      unmount();
    }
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

describe("a read tile (E-3)", () => {
  it("is Make's cover when the document has no lines of its own", () => {
    const { container } = draw(
      <ReadTile doc={doc("d1", { line: "", points: [] })} now={NOW} onOpen={() => {}} />,
    );
    expect(container.querySelector("[data-cover]")).not.toBeNull();
    expect(container.querySelector("[data-peek]")).toBeNull();
    expect(screen.getByRole("button", { name: "Read d1, unread" })).toHaveTextContent("New");
  });

  it("peeks at its own first lines when it has them", () => {
    const { container } = draw(<ReadTile doc={doc("d2")} now={NOW} onOpen={() => {}} />);
    expect(container.querySelector("[data-peek]")).toHaveTextContent("What read d2 says first.");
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
