// A cover is never blank (FIX-SPEC-VISUAL V-R7): a deck, a document or a sheet with no thumbnail
// shows its own first lines, read from `artifact.text` once the tile is near view; a file whose
// words cannot be read wears its kind's glyph at 22 px in its inset (DESIGN-ROUND-START-TILES 2.4).
// Never a title alone. The same cover on Make and on an area's `Made`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { EngineError, NotSentError } from "../../src/renderer/api";
import {
  COVER_INSET,
  CoverGlyph,
  coverLines,
  PieceTile,
  piecesFrom,
} from "../../src/renderer/app/make";
import { draw, everDrawn, fakeSources, file, holding, must, NOW } from "./board-fixtures";

const DECK = [
  "<!-- Slide number: 1 -->",
  "# Q1 launch plan",
  "Three launches, one budget",
  "![chart](chart.png)",
  "### Notes:",
  "Say the budget last",
  "<!-- Slide number: 2 -->",
  "# Second slide",
].join("\n");

const pieceOf = (name: string, id = "f1") => must(piecesFrom([file(id, name, "chat-m")], [])[0]);

afterEach(() => vi.unstubAllGlobals());

describe("coverLines", () => {
  it("takes a deck's first slide's words, without its notes or pictures", () => {
    expect(coverLines(DECK, "deck")).toEqual(["Q1 launch plan", "Three launches, one budget"]);
  });

  it("takes a document's first lines without markdown's marks or blank lines", () => {
    expect(
      coverLines("# Plan\n\n- **Grow** the list\n> Quote\n|---|---|\nLast", "document"),
    ).toEqual(["Plan", "Grow the list", "Quote", "Last"]);
  });

  it("shows a sheet's cells, never the reader's `Sheet:` label (M-17)", () => {
    expect(coverLines("Sheet: Sheet", "sheet")).toEqual([]);
    expect(coverLines('Sheet: Leads\nName,Title\n"Shah, Priya",VP Operations', "sheet")).toEqual([
      "Name, Title",
      "Shah, Priya, VP Operations",
    ]);
    // Empty cells and rows with none are left out.
    expect(coverLines("Sheet: A\nName,,Title\n,,\nSheet: B\nx", "sheet")).toEqual([
      "Name, Title",
      "x",
    ]);
    // A document's own words are its own: only a sheet's label is the reader's.
    expect(coverLines("Sheet: x\nMore", "document")).toEqual(["Sheet: x", "More"]);
  });
});

describe("a cover", () => {
  it("shows a deck's own first lines in an inset, with the kind's mark at its foot", async () => {
    const { sources, asked } = fakeSources({}, false, { f1: DECK });
    const { container } = draw(
      <PieceTile piece={pieceOf("Launch.pptx")} now={NOW} showSize={false} onOpen={() => {}} />,
      { sources },
    );
    const inset = await waitFor(() => must(container.querySelector("[data-cover-words]")));
    expect(inset).toHaveTextContent("Q1 launch plan");
    expect(inset).toHaveAttribute("data-tile-visual");
    // A thing's own words at 11 px, never under (M-12).
    expect(inset).toHaveClass("text-label", "leading-[1.35]");
    expect(asked).toContain("fileText:f1");
    expect(container.querySelector("[data-cover-mark]")).toBeNull();
  });

  it("wears its kind's glyph at 22 px in ink-3, centred in Make's own inset, when its words cannot be read (2.4)", async () => {
    const { sources, asked } = fakeSources({}, false, {});
    const { container } = draw(
      <PieceTile piece={pieceOf("Plan.doc.md")} now={NOW} showSize={false} onOpen={() => {}} />,
      { sources },
    );
    await waitFor(() => expect(asked).toContain("fileText:f1"));
    // The glyph comes once the read has answered with no words, never before (M-21).
    const mark = await waitFor(() => must(container.querySelector("[data-cover-mark]")));
    expect(mark).toHaveAttribute("data-tile-visual");
    expect(mark).toHaveAttribute("data-cover-glyph", "doc");
    const glyph = must(mark.querySelector('svg[data-icon="doc"]'));
    // C5, restated: was 28 px in ink, hanging in the tile; now 22 px in ink-3, in the inset.
    expect(glyph).toHaveAttribute("width", "22");
    expect(glyph).toHaveAttribute("height", "22");
    expect(mark).toHaveClass("text-ink-3");
    const inset = must(mark.closest("[data-cover-inset]"));
    // Make's own words box, its glyph centred.
    for (const one of [
      "relative",
      "mt-2.5",
      "min-h-[72px]",
      "flex-1",
      "rounded-md",
      "bg-paper",
      "shadow-(--shadow-line)",
      "items-center",
      "justify-center",
    ])
      expect(inset).toHaveClass(one);
    expect(container.querySelector("[data-kind-drawing], [data-cover-art]")).toBeNull();
    expect(container.querySelector("[data-cover-words]")).toBeNull();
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
    const { sources, asked } = fakeSources({}, false, { f1: DECK });
    draw(
      <PieceTile piece={pieceOf("Launch.pptx")} now={NOW} showSize={false} onOpen={() => {}} />,
      {
        sources,
      },
    );
    await waitFor(() => expect(observed.length).toBeGreaterThan(0));
    expect(asked.filter((a) => a.startsWith("fileText"))).toEqual([]);
    expect(screen.getByRole("button")).toBeVisible();
  });

  it("never reads a picture's or a canvas's words", async () => {
    const { sources, asked } = fakeSources({}, false, {});
    draw(
      <>
        <PieceTile piece={pieceOf("Ad.png", "p1")} now={NOW} showSize={false} onOpen={() => {}} />
        <PieceTile
          piece={must(
            piecesFrom([file("c1", "Pipeline.canvas.tsx", "chat-m", { kind: "canvas" })], [])[0],
          )}
          now={NOW}
          showSize={false}
          onOpen={() => {}}
        />
      </>,
      { sources },
    );
    await new Promise((done) => setTimeout(done, 20));
    expect(asked.filter((a) => a.startsWith("fileText"))).toEqual([]);
  });
});

describe("a cover whose read Atlas never answered (ESO-188)", () => {
  /** Sources whose `fileText` fails with `failure` the first `times` reads, then answers. */
  function failingFirst(failure: () => Error, times: number, text: string) {
    const { sources: base } = fakeSources({}, false, { f1: text });
    const reads: string[] = [];
    let left = times;
    const sources = new Proxy(base, {
      get: (target, name: string) =>
        name === "fileText"
          ? async (id: string) => {
              reads.push(id);
              if (left-- > 0) throw failure();
              return target.fileText(id);
            }
          : Reflect.get(target, name),
    });
    return { sources, reads };
  }
  const noAnswer = () => new EngineError(null, "Atlas didn't answer in time.");
  const tile = (name: string) => (
    <PieceTile piece={pieceOf(name)} now={NOW} showSize={false} onOpen={() => {}} />
  );

  afterEach(() => vi.useRealTimers());

  it("reads again after a read with no answer in time, and shows its words, never its glyph", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { sources, reads } = failingFirst(noAnswer, 2, "# Board prep\nAgenda");
    const { container } = draw(tile("Board prep.docx"), { sources });
    await waitFor(() => expect(reads).toHaveLength(1));
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(container.querySelector("[data-cover-mark], [data-cover-unread]")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    const words = await waitFor(() => must(container.querySelector("[data-cover-words]")));
    expect(words).toHaveTextContent("Board prep");
    expect(reads).toHaveLength(3);
  });

  it("says its preview didn't load after four reads with no answer, and asks no more", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { sources, reads } = failingFirst(noAnswer, 99, "never read");
    const { container } = draw(tile("Board prep.docx"), { sources });
    await waitFor(() => expect(reads).toHaveLength(1));
    await act(() => vi.advanceTimersByTimeAsync(1_000 + 2_000 + 4_000));
    const unread = await waitFor(() => must(container.querySelector("[data-cover-unread]")));
    expect(unread).toHaveTextContent("Preview didn't load");
    expect(container.querySelector("[data-cover-mark]")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(reads).toHaveLength(4);
  });

  it("reads again when Atlas answers again after its preview didn't load", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { sources, reads } = failingFirst(() => new NotSentError(), 4, "# Board prep\nAgenda");
    const { container, client } = draw(tile("Board prep.docx"), { sources });
    await waitFor(() => expect(reads).toHaveLength(1));
    await act(() => vi.advanceTimersByTimeAsync(1_000 + 2_000 + 4_000));
    await waitFor(() => must(container.querySelector("[data-cover-unread]")));
    // What `useReachChanges` does when the socket opens again.
    await act(() =>
      client.refetchQueries({ predicate: (query) => query.state.status === "error" }),
    );
    const words = await waitFor(() => must(container.querySelector("[data-cover-words]")));
    expect(words).toHaveTextContent("Board prep");
    expect(reads).toHaveLength(5);
  });

  it("wears its glyph at once when Atlas answered that it can't read the file", async () => {
    const { sources, reads } = failingFirst(
      () => new EngineError(RPC_ERROR_CODES.INVALID_PARAMS, "File is not a zip file"),
      1,
      "never read",
    );
    const { container } = draw(tile("Pilot plan.docx"), { sources });
    await waitFor(() => must(container.querySelector("[data-cover-mark]")));
    expect(container.querySelector("[data-cover-unread]")).toBeNull();
    expect(reads).toHaveLength(1);
  });
});

describe("a cover's glyph, the kind's own from the app's icon set (V-R27, V-R28)", () => {
  const TABLE = [
    ["document", "doc"],
    ["sheet", "grid"],
    ["deck", "computer"],
    ["picture", "camera"],
    ["canvas", "dashboard"],
    ["video", "play"],
    ["other", "file"],
    ["list", "people"],
  ] as const;

  for (const [kind, glyph] of TABLE)
    it(`draws ${glyph} for a ${kind} at 22 px in ink-3, and nothing larger (2.4)`, () => {
      const { container } = draw(<CoverGlyph kind={kind} />);
      const mark = must(container.querySelector("[data-cover-mark]"));
      expect(mark).toHaveAttribute("data-cover-glyph", glyph);
      expect(mark).toHaveAttribute("data-tile-visual");
      // C5, restated: was 28 px in ink; now 22 px in ink-3, on the inset's chalk.
      expect(mark).toHaveClass("text-ink-3");
      expect(mark).not.toHaveClass("size-7");
      const svgs = container.querySelectorAll("svg");
      expect(svgs).toHaveLength(1);
      expect(svgs[0]).toHaveAttribute("data-icon", glyph);
      expect(svgs[0]).toHaveAttribute("width", "22");
    });

  it("draws a picture whose bytes cannot be read as its cover, with its title, in Make's own tile", async () => {
    const { container } = draw(
      <PieceTile
        piece={pieceOf("Globex renewal banner.png", "p1")}
        now={NOW}
        showSize={false}
        onOpen={() => {}}
      />,
    );
    const cover = await waitFor(() => must(container.querySelector("[data-cover]")));
    expect(cover).toHaveTextContent("Globex renewal banner");
    expect(cover.querySelector("[data-cover-mark]")).toHaveAttribute("data-cover-glyph", "camera");
  });
});

describe("PieceTile's head comment (M-26)", () => {
  it("names neither 40 px nor 28 px", () => {
    const source = readFileSync(
      join(__dirname, "..", "..", "src", "renderer", "app", "make", "PieceTile.tsx"),
      "utf8",
    );
    expect(source).not.toMatch(/40 px|28 px/);
  });
});

describe("a cover whose text is empty (N-6: the empty inset found on the preview)", () => {
  // A file's text that says nothing: none, only spaces and line ends, or only control characters
  // (an Office file read as text, as the preview's own `Q4 territory.xlsx` is).
  const EMPTY = ["", "   \n\t \n", "\u0000".repeat(40), "\u0000\u0000\n\u0000\u0007\n"];
  const CASES = [
    ["Accounts.xlsx", "grid"],
    ["Launch.pptx", "computer"],
    ["Plan.doc.md", "doc"],
  ] as const;

  for (const [name, art] of CASES)
    for (const text of EMPTY)
      it(`draws ${art} for ${name} with ${JSON.stringify(text.slice(0, 6))}, and no inset`, async () => {
        const { sources, asked } = fakeSources({}, false, { f1: text });
        const { container } = draw(
          <PieceTile piece={pieceOf(name)} now={NOW} showSize={false} onOpen={() => {}} />,
          { sources },
        );
        await waitFor(() => expect(asked).toContain("fileText:f1"));
        await new Promise((done) => setTimeout(done, 20));
        expect(container.querySelector("[data-cover-words]")).toBeNull();
        expect(container.querySelector("[data-cover-mark]")).toHaveAttribute(
          "data-cover-glyph",
          art,
        );
      });

  it("draws a sheet with only the reader's label as its kind's glyph, with no inset (M-17)", async () => {
    const { sources, asked } = fakeSources({}, false, { f1: "Sheet: Sheet\n" });
    const { container } = draw(
      <PieceTile
        piece={pieceOf("Empty forecast.xlsx")}
        now={NOW}
        showSize={false}
        onOpen={() => {}}
      />,
      { sources },
    );
    await waitFor(() => expect(asked).toContain("fileText:f1"));
    await new Promise((done) => setTimeout(done, 20));
    expect(container.querySelector("[data-cover-words]")).toBeNull();
    expect(container.querySelector("[data-cover-mark]")).toHaveAttribute(
      "data-cover-glyph",
      "grid",
    );
  });

  it("reads no line out of control characters", () => {
    expect(coverLines("\u0000\u0000\u0000", "sheet")).toEqual([]);
    expect(coverLines("# Plan\u0000\n\u0007Grow the list", "document")).toEqual([
      "Plan",
      "Grow the list",
    ]);
  });
});

/** Whether `el`'s class list holds every class of `constant`. */
const holdsAll = (el: Element | null, constant: string) =>
  !!el && constant.split(" ").every((one) => el.classList.contains(one));

describe("a cover's waiting room is its inset, empty and still (M-22a)", () => {
  const deck = () => (
    <PieceTile piece={pieceOf("Launch.pptx")} now={NOW} showSize={false} onOpen={() => {}} />
  );

  it("draws the one inset all three answers share, with nothing in it, while the read is held", async () => {
    const held = holding("fileText");
    const { container } = draw(deck(), { sources: held.sources });
    await waitFor(() => expect(held.asked).toContain("fileText:f1"));
    const rooms = container.querySelectorAll("[data-tile-waiting]");
    expect(rooms).toHaveLength(1);
    const room = must(rooms[0]);
    // Restated (M-21 on #330 said the room was never an inset): its class list is the constant.
    expect(room.getAttribute("class")).toBe(COVER_INSET);
    expect(room.childElementCount).toBe(0);
    expect(room.textContent).toBe("");
    for (const part of ["[data-peek]", "[data-cover-words]", "[data-cover-glyph]", "[data-meta]"])
      expect(container.querySelector(part)).toBeNull();
  });

  it.each([
    ["with words", { text: DECK, truncated: false }, "[data-cover-words]"],
    ["with no words", { text: "" }, "[data-cover-inset]"],
    ["refused", null, "[data-cover-inset]"],
  ] as const)("hands its box to the answer %s: the same constant", async (_, answer, box) => {
    const held = holding("fileText");
    const { container } = draw(deck(), { sources: held.sources });
    await waitFor(() => expect(held.asked).toContain("fileText:f1"));
    if (answer) held.release(answer);
    else held.refuse(new Error("unreadable"));
    await waitFor(() => expect(container.querySelector("[data-tile-waiting]")).toBeNull());
    expect(holdsAll(container.querySelector(box), COVER_INSET)).toBe(true);
  });
});

describe("a cover while its read is unanswered (M-21)", () => {
  const deck = () => (
    <PieceTile piece={pieceOf("Launch.pptx")} now={NOW} showSize={false} onOpen={() => {}} />
  );

  it("is its title over an empty room, then its words, and never its glyph", async () => {
    const held = holding("fileText");
    const glyph = everDrawn(document.body, "[data-cover-glyph]");
    const { container } = draw(deck(), { sources: held.sources });
    await waitFor(() => expect(held.asked).toContain("fileText:f1"));
    const cover = must(container.querySelector("[data-cover]"));
    expect(cover).toHaveTextContent("Launch");
    expect(cover.querySelectorAll("[data-tile-waiting]")).toHaveLength(1);
    expect(container.querySelector("[data-cover-glyph]")).toBeNull();
    expect(container.querySelector("[data-cover-words]")).toBeNull();
    held.release({ text: DECK, truncated: false });
    await waitFor(() => expect(container.querySelector("[data-cover-words]")).not.toBeNull());
    expect(container.querySelector("[data-tile-waiting]")).toBeNull();
    expect(glyph()).toBe(false);
  });

  it.each([
    ["answered with no words", (held: ReturnType<typeof holding>) => held.release({ text: "" })],
    ["refused", (held: ReturnType<typeof holding>) => held.refuse(new Error("unreadable"))],
  ])("draws its glyph only once %s", async (_, answer) => {
    const held = holding("fileText");
    const { container } = draw(deck(), { sources: held.sources });
    await waitFor(() => expect(held.asked).toContain("fileText:f1"));
    expect(container.querySelector("[data-cover-glyph]")).toBeNull();
    answer(held);
    await waitFor(() =>
      expect(container.querySelector("[data-cover-glyph]")).toHaveAttribute(
        "data-cover-glyph",
        "computer",
      ),
    );
    expect(container.querySelector("[data-tile-waiting]")).toBeNull();
    expect(container.querySelector("[data-cover-words]")).toBeNull();
  });

  it("waits in its room, with no glyph, while it is not near view", async () => {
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
    const { sources, asked } = fakeSources({}, false, { f1: DECK });
    const { container } = draw(deck(), { sources });
    await waitFor(() => expect(observed.length).toBeGreaterThan(0));
    expect(container.querySelector("[data-tile-waiting]")).not.toBeNull();
    expect(container.querySelector("[data-cover-glyph]")).toBeNull();
    expect(asked.filter((a) => a.startsWith("fileText"))).toEqual([]);
  });

  it("draws a kind with no words to read with its glyph at once, never waiting", async () => {
    const waiting = everDrawn(document.body, "[data-tile-waiting]");
    const { sources, asked } = fakeSources();
    const { container } = draw(
      <PieceTile
        piece={must(piecesFrom([file("v1", "Clip.mp4", "chat-m", { kind: "video" })], [])[0])}
        now={NOW}
        showSize={false}
        onOpen={() => {}}
      />,
      { sources },
    );
    expect(container.querySelector("[data-cover-glyph]")).toHaveAttribute(
      "data-cover-glyph",
      "play",
    );
    await new Promise((done) => setTimeout(done, 20));
    expect(waiting()).toBe(false);
    expect(asked.filter((a) => a.startsWith("fileText"))).toEqual([]);
  });

  it("draws words it kept from before on its first paint, never waiting", () => {
    const { sources } = fakeSources();
    const drawn = draw(<span />, { sources });
    drawn.client.setQueryData(["cover-words", "f1"], ["Q1 launch plan"]);
    const waiting = everDrawn(document.body, "[data-tile-waiting]");
    drawn.redraw(deck());
    expect(drawn.container.querySelector("[data-cover-words]")).toHaveTextContent("Q1 launch plan");
    expect(waiting()).toBe(false);
  });

  it("marks a picture's room as waiting until its bytes come", async () => {
    const held = holding("fileBytes");
    const { container } = draw(
      <PieceTile piece={pieceOf("Ad.png", "p1")} now={NOW} showSize={false} onOpen={() => {}} />,
      { sources: held.sources },
    );
    await waitFor(() => expect(held.asked).toContain("fileBytes:p1"));
    expect(container.querySelector("[data-tile-waiting]")).not.toBeNull();
    held.release(new Uint8Array([1, 2, 3]));
    await waitFor(() => expect(container.querySelector("[data-tile-waiting]")).toBeNull());
    expect(container.querySelector("[data-piece-picture]")).not.toBeNull();
  });
});
