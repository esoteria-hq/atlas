// An area's reads (FIX-SPEC-AREAS 6; RULINGS-AREAS S-10, A-R23): a document is placed by the chat it
// was started from (a started-here chat, or a campaign's on Sales), then by the skill that wrote it,
// never by its title; one from another area's chat is that area's alone; one with neither is in no
// area. Operations adds today's briefs, first.
import { describe, expect, it } from "vitest";
import { boardShelves } from "../../src/renderer/app/work/board";
import { readsOf } from "../../src/renderer/app/work/board/reads-of";
import { area, campaign, doc, emptyReads, file, started } from "./board-fixtures";

const NONE = { here: new Set<string>(), elsewhere: new Set<string>() };

describe("readsOf", () => {
  it("places a document from a chat started on Marketing in Marketing, and in no other area", () => {
    const read = doc("d1", { session: "chat-m" });
    const marketing = emptyReads("marketing", {
      started: [started("s", "marketing", "chat-m")],
      documents: [read],
    });
    expect(boardShelves(marketing).reads.map((d) => d.id)).toEqual(["d1"]);
    for (const id of ["finance", "operations"] as const) {
      const other = emptyReads(id, { startedElsewhere: new Set(["chat-m"]), documents: [read] });
      expect(boardShelves(other).reads).toEqual([]);
    }
  });

  it("keeps a document from another area's chat out, even when its skill is this area's", () => {
    const read = doc("d1", { session: "chat-m", skillId: "bundled:cash-forecast" });
    const finance = emptyReads("finance", {
      startedElsewhere: new Set(["chat-m"]),
      documents: [read],
    });
    expect(boardShelves(finance).reads).toEqual([]);
  });

  it("keeps a campaign's documents for Sales alone", () => {
    const read = doc("d1", { session: "chat-c1", skillId: "bundled:competitor-pulse" });
    const marketing = emptyReads("marketing", { campaigns: [campaign("c1")], documents: [read] });
    expect(boardShelves(marketing).reads).toEqual([]);
  });

  it("places a document with no known chat by its skill id alone, bundled or bare", () => {
    const docs = [
      doc("a", { skillId: "bundled:competitor-pulse" }),
      doc("b", { skillId: "marketing-plan" }),
      doc("c", { skillId: "bundled:cash-forecast" }),
    ];
    expect(readsOf(area("marketing"), docs, NONE).map((d) => d.id)).toEqual(["a", "b"]);
    expect(readsOf(area("finance"), docs, NONE).map((d) => d.id)).toEqual(["c"]);
  });

  it("places a document with neither a known chat nor a skill in no area, whatever its title says", () => {
    const read = doc("d1", { title: "Marketing plan for Q1: cash forecast and vendor check" });
    for (const id of ["sales", "marketing", "finance", "operations"] as const)
      expect(readsOf(area(id), [read], NONE)).toEqual([]);
  });

  it("puts the newest first, and an unread one first among equals", () => {
    const here = { here: new Set(["chat"]), elsewhere: new Set<string>() };
    const docs = [
      doc("old", { session: "chat", at: "2026-11-10T09:00:00Z" }),
      doc("read", { session: "chat", at: "2026-11-12T09:00:00Z", readAt: "2026-11-12T10:00:00Z" }),
      doc("unread", { session: "chat", at: "2026-11-12T09:00:00Z" }),
    ];
    expect(readsOf(area("marketing"), docs, here).map((d) => d.id)).toEqual([
      "unread",
      "read",
      "old",
    ]);
  });
});

describe("a thing on the page once (S-22)", () => {
  const withRows = (files: ReturnType<typeof file>[], documents: ReturnType<typeof doc>[]) =>
    boardShelves(
      emptyReads("marketing", {
        started: [started("s", "marketing", "chat-m")],
        files,
        documents,
      }),
    );

  it("puts a .doc.md with a document row in Reads, with its own lines and New, and not in Made", () => {
    const shelves = withRows(
      [file("plan", "Launch plan.doc.md", "chat-m")],
      [doc("plan-doc", { session: "chat-m", file: "plan", line: "Three launches, one budget." })],
    );
    expect(shelves.reads.map((d) => d.id)).toEqual(["plan-doc"]);
    expect(shelves.reads[0]?.line).toBe("Three launches, one budget.");
    expect(shelves.reads[0]?.readAt).toBeNull();
    expect(shelves.made).toEqual([]);
  });

  it("puts a PDF Atlas wrote with a document row in Reads, not Made", () => {
    const shelves = withRows(
      [file("pdf", "Pricing memo.pdf", "chat-m", { kind: "pdf" })],
      [doc("pdf-doc", { session: "chat-m", file: "pdf" })],
    );
    expect(shelves.reads.map((d) => d.id)).toEqual(["pdf-doc"]);
    expect(shelves.made).toEqual([]);
  });

  it("puts a deck with a document row in Made and not Reads", () => {
    const shelves = withRows(
      [file("deck", "Launch deck.pptx", "chat-m")],
      [doc("deck-doc", { session: "chat-m", file: "deck" }), doc("other", { session: "chat-m" })],
    );
    expect(shelves.made.map((p) => p.id)).toEqual(["deck"]);
    expect(shelves.reads.map((d) => d.id)).toEqual(["other"]);
  });

  it("keeps a document in Reads when its file is not on the page", () => {
    // Its file was made in another area's chat: this area draws no piece of it.
    const shelves = withRows(
      [file("deck", "Launch deck.pptx", "chat-x")],
      [doc("deck-doc", { session: "chat-m", file: "deck" })],
    );
    expect(shelves.reads.map((d) => d.id)).toEqual(["deck-doc"]);
  });
});

describe("Sales' reads (S-23)", () => {
  it("draws a written document with a row as a Read tile on Sales, not in Made", () => {
    const shelves = boardShelves(
      emptyReads("sales", {
        campaigns: [campaign("c1")],
        files: [file("battle", "Battlecard.doc.md", "chat-c1")],
        documents: [doc("battle-doc", { session: "chat-c1", file: "battle" })],
      }),
    );
    expect(shelves.reads.map((d) => d.id)).toEqual(["battle-doc"]);
    expect(shelves.made).toEqual([]);
  });
});

describe("Operations' reads", () => {
  it("lead with today's briefs, then the rest newest first", () => {
    const reads = emptyReads("operations", {
      started: [started("s", "operations", "chat-o")],
      documents: [
        doc("newest", { session: "chat-o", at: "2026-11-13T14:00:00Z" }),
        doc("brief", { kind: "pre", forDate: "2026-11-13", at: "2026-11-13T07:00:00Z" }),
        doc("yesterday-brief", { kind: "pre", forDate: "2026-11-12" }),
        doc("older", { session: "chat-o", at: "2026-11-11T09:00:00Z" }),
      ],
    });
    expect(boardShelves(reads).reads.map((d) => d.id)).toEqual(["brief", "newest", "older"]);
  });

  it("hold no post-meeting write-up, nor does any area, though Sales' starter shares its skill", () => {
    // The engine stamps a brief with the skill that wrote it: `bundled:<skill>`, or the bare name
    // when the brief failed before its skill loaded.
    const writeUps = [
      doc("write-up", { kind: "post", skillId: "bundled:meeting-write-up" }),
      doc("failed-write-up", { kind: "post", skillId: "meeting-write-up" }),
    ];
    for (const id of ["sales", "marketing", "finance", "operations"] as const)
      expect(boardShelves(emptyReads(id, { documents: writeUps })).reads).toEqual([]);
  });

  it("are the only area that holds a brief", () => {
    const brief = doc("brief", { kind: "pre", forDate: "2026-11-13" });
    expect(boardShelves(emptyReads("finance", { documents: [brief] })).reads).toEqual([]);
  });
});
