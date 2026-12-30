// What a cover shows of the thing itself, from its own words.
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import type { DocSummary } from "../../src/renderer/api/documents";
import { buildUnifiedLibrary, isUnread } from "../../src/renderer/app/library/library-model";
import { cellsOf, openingOf } from "../../src/renderer/app/make/cover-words";

describe("a cover's first words", () => {
  it("are a page's first lines, one that only repeats its name left out", () => {
    const text =
      "# Vendor contract\n\nThis agreement starts on 1 February.\n\n- Term: twelve months\n";
    expect(openingOf(text, "Vendor contract.docx", "Vendor contract")).toEqual({
      head: "This agreement starts on 1 February.",
      lines: ["Term: twelve months"],
    });
    expect(openingOf("Vendor contract", "a.docx", "Vendor contract")).toBeNull();
    expect(openingOf(" \n--\n", "a.docx", "A")).toBeNull();
  });

  it("are a deck's first slide alone", () => {
    const deck =
      "<!-- Slide number: 1 -->\n# Q4 closed at 112%\nBoard update\n<!-- Slide number: 2 -->\n# Risks";
    expect(openingOf(deck, "Board.pptx", "Board")).toEqual({
      head: "Q4 closed at 112%",
      lines: ["Board update"],
    });
  });

  it("are a web page's words, never its code", () => {
    const html =
      "<html><head><title>x</title><style>p{color:red}</style></head><body><h1>Winners</h1><table><tr><th>Season</th><th>Winner</th></tr></table><script>run()</script></body></html>";
    expect(openingOf(html, "dash.html", "Dash")).toEqual({
      head: "Winners",
      lines: ["Season · Winner"],
    });
  });

  it("are a plain table's cells, and no other file's", () => {
    expect(cellsOf('Tier,"Price"\nTeam,20\n', "prices.csv")).toEqual([
      ["Tier", "Price"],
      ["Team", "20"],
    ]);
    expect(cellsOf("Tier,Price", "prices.txt")).toBeNull();
    expect(cellsOf("", "prices.csv")).toBeNull();
  });
});

describe("one thing once on the shelf", () => {
  const file = (id: string, name: string, kind: ArtifactView["kind"]) =>
    ({ id, name, kind, session_id: "chat", created_at: 1, size: 1 }) as ArtifactView;
  const doc = (id: string, kind: DocSummary["kind"], attached: string, readAt: string | null) =>
    ({
      id,
      kind,
      title: id,
      line: "",
      at: "2026-12-25T06:00:00Z",
      forDate: "2026-12-25",
      readAt,
      attachment: { file: attached },
    }) as unknown as DocSummary;

  it("shows a chat's document as its file, still unread, and a report as the report", () => {
    const items = buildUnifiedLibrary({
      files: [file("plan", "Plan.docx", "office"), file("check", "Check.md", "markdown")],
      docs: [doc("plan-doc", "document", "plan", null), doc("check-doc", "routine", "check", null)],
      jobs: [],
    });
    expect(items.map((item) => item.id).sort()).toEqual(["brief:check-doc", "piece:plan"]);
    expect(items.every(isUnread)).toBe(true);
  });

  it("keeps a read document's file read", () => {
    const [only] = buildUnifiedLibrary({
      files: [file("plan", "Plan.docx", "office")],
      docs: [doc("plan-doc", "document", "plan", "2026-12-25T07:00:00Z")],
      jobs: [],
    });
    expect(only && isUnread(only)).toBe(false);
  });
});
