// What Make's gallery shows (FIX-SPEC-R6 S12, S24): files as pieces, a make's files as one
// piece's versions, newest first, under Today and Earlier on the user's own clock.
import { describe, expect, it } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import type { MadeHere } from "../../src/renderer/app/make/made-here";
import {
  filtersFor,
  pieceKindOf,
  piecesFrom,
  searched,
  shelvesOf,
  waitingMakes,
} from "../../src/renderer/app/make/pieces";

const at = (y: number, m: number, d: number, h = 12, min = 0) =>
  new Date(y, m - 1, d, h, min).getTime() / 1000;

let n = 0;
function file(over: Partial<ArtifactView> & Pick<ArtifactView, "name">): ArtifactView {
  n += 1;
  return {
    id: `file-${n}`,
    task_id: "task",
    session_id: "chat-elsewhere",
    reply_id: 1,
    kind: "image",
    media_type: "image/png",
    size: 1000,
    digest: `d${n}`,
    created_at: at(2026, 11, 10),
    ...over,
  };
}

const made = (over: Partial<MadeHere>): MadeHere => ({
  id: "make-1",
  session: "chat-make",
  kind: "deck",
  ratio: "1:1",
  words: "the Acme renewal",
  files: [],
  startedAt: at(2026, 11, 10) * 1000,
  ...over,
});

describe("pieces", () => {
  it("makes a make's files of its kind one piece, newest as its face", () => {
    const first = file({
      name: "Acme v1.pptx",
      kind: "office",
      session_id: "chat-make",
      created_at: at(2026, 11, 10, 9),
    });
    const second = file({
      name: "Acme v2.pptx",
      kind: "office",
      session_id: "chat-make",
      created_at: at(2026, 11, 10, 10),
    });
    const other = file({ name: "Harbour.png", created_at: at(2026, 11, 10, 11) });
    const pieces = piecesFrom([first, second, other], [made({})]);
    expect(pieces.map((piece) => piece.versions.map((v) => v.name))).toEqual([
      ["Harbour.png"],
      ["Acme v2.pptx", "Acme v1.pptx"],
    ]);
    expect(pieces[1]?.made?.words).toBe("the Acme renewal");
  });

  it("keeps every file made elsewhere a piece of its own, newest first", () => {
    const a = file({ name: "a.png", created_at: at(2026, 11, 1) });
    const b = file({ name: "b.png", created_at: at(2026, 11, 3) });
    const c = file({ name: "c.png", created_at: at(2026, 11, 2) });
    expect(piecesFrom([a, b, c], []).map((piece) => piece.versions[0]?.name)).toEqual([
      "b.png",
      "c.png",
      "a.png",
    ]);
  });

  it("shows a Canvas once and a Doc once, each with its versions", () => {
    const canvas = [1, 2, 3].map((hour) =>
      file({
        name: "atlas-seed-menlo.canvas.tsx",
        kind: "canvas",
        version_of: "canvas-1",
        session_id: `chat-${hour}`,
        created_at: at(2026, 11, 17, hour),
      }),
    );
    const doc = [4, 5, 6, 7].map((hour) =>
      file({
        name: "Atlas-first-signup-kit-v2.doc.md",
        kind: "doc",
        version_of: "doc-1",
        created_at: at(2026, 11, 17, hour),
      }),
    );
    const pieces = piecesFrom([...doc, ...canvas].reverse(), []);
    expect(pieces.map((piece) => piece.versions.map((v) => v.id))).toEqual([
      [doc[3]?.id, doc[2]?.id, doc[1]?.id, doc[0]?.id],
      [canvas[2]?.id, canvas[1]?.id, canvas[0]?.id],
    ]);
  });

  it("shows a deck the chat and its Subagents each saved as one piece, with every save", () => {
    const save = (session: string, hour: number, minute: number) =>
      file({
        name: "fabrikam-kickoff.pptx",
        kind: "office",
        session_id: session,
        root_session_id: "chat-fabrikam",
        created_at: at(2026, 11, 25, hour, minute),
      });
    const storyboard = save("subagent-storyboard", 9, 55);
    const own = save("chat-fabrikam", 9, 56);
    const built = save("subagent-build", 9, 58);
    const pieces = piecesFrom([built, own, storyboard], []);
    expect(pieces.map((piece) => piece.versions.map((v) => v.id))).toEqual([
      [built.id, own.id, storyboard.id],
    ]);
  });

  it("puts a Subagent's save of a make's kind in that make's piece", () => {
    const fromSubagent = file({
      name: "Acme.pptx",
      kind: "office",
      session_id: "subagent-build",
      root_session_id: "chat-make",
    });
    const pieces = piecesFrom([fromSubagent], [made({})]);
    expect(pieces.map((piece) => [piece.id, piece.made?.id])).toEqual([["make-1:deck", "make-1"]]);
    expect(waitingMakes([made({})], [fromSubagent])).toEqual([]);
  });

  it("shows a file Atlas saved again under its name in one chat once, with its versions", () => {
    const saves = [9, 10, 11, 12].map((hour) =>
      file({
        name: "Atlas Referral Program - Draft v1.docx",
        kind: "office",
        session_id: "chat-referral",
        task_id: hour < 11 ? "ask-1" : "ask-2",
        created_at: at(2026, 11, 17, hour),
      }),
    );
    const tracker = file({
      name: "Atlas Referral Tracker.xlsx",
      kind: "office",
      session_id: "chat-referral",
      created_at: at(2026, 11, 17, 10, 30),
    });
    const sameNameElsewhere = file({
      name: "Atlas Referral Program - Draft v1.docx",
      kind: "office",
      session_id: "chat-other",
      created_at: at(2026, 11, 17, 8),
    });
    const deer = file({ name: "deer.png", session_id: "chat-deer", created_at: at(2026, 11, 16) });
    const pieces = piecesFrom([...saves, tracker, sameNameElsewhere, deer].reverse(), []);
    expect(pieces.map((piece) => piece.versions.map((v) => v.id))).toEqual([
      [saves[3]?.id, saves[2]?.id, saves[1]?.id, saves[0]?.id],
      [tracker.id],
      [sameNameElsewhere.id],
      [deer.id],
    ]);
    expect(
      shelvesOf(pieces, at(2026, 11, 17, 20) * 1000).map((shelf) => shelf.pieces.length),
    ).toEqual([3, 1]);
  });

  it("keeps a make's other files beside its Doc, and a Canvas changed elsewhere one piece", () => {
    const pdf = file({
      name: "Kit.pdf",
      kind: "pdf",
      session_id: "chat-make",
      created_at: at(2026, 11, 17, 8),
    });
    const doc = file({
      name: "Kit.doc.md",
      kind: "doc",
      version_of: "doc-1",
      session_id: "chat-make",
      created_at: at(2026, 11, 17, 9),
    });
    const canvas = [10, 11].map((hour) =>
      file({
        name: "Menlo.canvas.tsx",
        kind: "canvas",
        version_of: "canvas-1",
        session_id: hour === 10 ? "chat-make" : "chat-elsewhere",
        created_at: at(2026, 11, 17, hour),
      }),
    );
    const pieces = piecesFrom(
      [canvas[1], canvas[0], doc, pdf].filter((f) => !!f),
      [made({ kind: "any" })],
    );
    expect(pieces.map((piece) => piece.versions.map((v) => v.id))).toEqual([
      [canvas[1]?.id, canvas[0]?.id],
      [doc.id],
      [pdf.id],
    ]);
    expect(pieces.map((piece) => piece.made?.id ?? null)).toEqual(["make-1", "make-1", "make-1"]);
  });

  it("leaves out text and markdown, and draws a kind it does not know as paper (S24)", () => {
    expect(pieceKindOf({ kind: "markdown", name: "notes.md" })).toBeNull();
    expect(pieceKindOf({ kind: "text", name: "log.txt" })).toBeNull();
    expect(pieceKindOf({ kind: "hologram" as ArtifactView["kind"], name: "x.holo" })).toBe("other");
    expect(pieceKindOf({ kind: "office", name: "Q1.xlsx" })).toBe("sheet");
    expect(pieceKindOf({ kind: "office", name: "Pitch.pptx" })).toBe("deck");
    expect(pieceKindOf({ kind: "office", name: "Brief.docx" })).toBe("document");
    expect(pieceKindOf({ kind: "pdf", name: "Brief.pdf" })).toBe("document");
    expect(pieceKindOf({ kind: "canvas", name: "Board" })).toBe("canvas");
  });

  it("shelves Today and Earlier across midnight on the user's own clock", () => {
    const now = new Date(2026, 10, 12, 0, 30).getTime();
    const late = file({ name: "late.png", created_at: at(2026, 11, 11, 23, 50) });
    const early = file({ name: "early.png", created_at: at(2026, 11, 12, 0, 10) });
    const shelves = shelvesOf(piecesFrom([late, early], []), now);
    expect(shelves.map((s) => [s.label, s.pieces.map((p) => p.versions[0]?.name)])).toEqual([
      ["Today", ["early.png"]],
      ["Earlier", ["late.png"]],
    ]);
  });

  it("splits Earlier by month when asked", () => {
    const now = new Date(2026, 10, 12).getTime();
    const oct = file({ name: "oct.png", created_at: at(2026, 10, 5) });
    const sep = file({ name: "sep.png", created_at: at(2026, 9, 5) });
    const old = file({ name: "old.png", created_at: at(2025, 9, 5) });
    expect(shelvesOf(piecesFrom([oct, sep, old], []), now, true).map((s) => s.label)).toEqual([
      "October",
      "September",
      "September 2025",
    ]);
  });

  it("finds a piece by its name or by what was asked", () => {
    const deck = file({ name: "Pitch.pptx", kind: "office", session_id: "chat-make" });
    const pic = file({ name: "Harbour.png" });
    const pieces = piecesFrom([deck, pic], [made({})]);
    expect(searched(pieces, "acme").map((p) => p.versions[0]?.name)).toEqual(["Pitch.pptx"]);
    expect(searched(pieces, "harb").map((p) => p.versions[0]?.name)).toEqual(["Harbour.png"]);
  });
});

describe("the segmented control", () => {
  it("is not drawn with pieces of one kind only", () => {
    expect(filtersFor(piecesFrom([file({ name: "a.png" }), file({ name: "b.png" })], []))).toEqual(
      [],
    );
  });

  it("offers only kinds that have pieces, in its order", () => {
    const pieces = piecesFrom(
      [
        file({ name: "a.png" }),
        file({ name: "b.xlsx", kind: "office" }),
        file({ name: "c.pptx", kind: "office" }),
      ],
      [],
    );
    expect(filtersFor(pieces).map((f) => f.label)).toEqual(["All", "Pictures", "Decks", "Sheets"]);
  });
});

describe("makes still waiting", () => {
  it("are the ones with no file of their kind, newest first", () => {
    const older = made({ id: "m1", session: "s1", startedAt: 1 });
    const newer = made({ id: "m2", session: "s2", startedAt: 2 });
    const done = made({ id: "m3", session: "s3", startedAt: 3 });
    const files = [
      file({ name: "x.pptx", kind: "office", session_id: "s3" }),
      file({ name: "x.png", session_id: "s1" }),
    ];
    expect(waitingMakes([older, newer, done], files).map((m) => m.id)).toEqual(["m2", "m1"]);
  });
});
