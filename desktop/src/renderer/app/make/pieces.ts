// What the gallery shows (FIX-SPEC-R6 S12, S24): Atlas's published files as pieces. A file made
// from Make's box is one version of its piece (one piece per chat and kind, newest as its face).
// The files of one Doc or Canvas (each save or version is a file of its own) are one piece's
// versions wherever each was made. Any other file Atlas saved again under its name in one chat (a
// Subagent's files are the chat's that started it) is one piece too, its saves its versions, as
// Documents keeps the newest of a name per chat.
// Pieces run newest first, under Today and Earlier (with more than 60, Earlier is split by month).
import type { ArtifactView } from "../../../contract/generated";
import { chatOf } from "../../api/published-files";
import { dayKeyOf } from "../../lib/time";
import type { PieceKind } from "./kinds";
import type { MadeHere } from "./made-here";

export interface Piece {
  /** `of:<id>` for a Doc's or Canvas's files, else the made-here record's id and kind for a piece
   * made from the box, else its first file's id. */
  id: string;
  kind: PieceKind;
  /** Newest first; the first is the piece's face. */
  versions: readonly ArtifactView[];
  /** What was asked from the box, when it was made there. */
  made: MadeHere | null;
  /** Its newest version's time, in ms. */
  at: number;
}

const DECKS = /\.(pptx?|key|odp)$/i;
const SHEETS = /\.(xlsx?|xlsm|csv|ods|numbers)$/i;
/** The kinds the gallery shows; the others a file can be (text, markdown, other) stay out. */
const SHOWN = new Set(["image", "office", "canvas", "doc", "pdf", "video"]);
/** Every kind this desktop knows; one it doesn't (a newer engine's) is a paper tile (S24). */
const KNOWN = new Set([...SHOWN, "text", "markdown", "other"]);

/** The gallery's kind for a file; null for one the gallery leaves out. */
export function pieceKindOf(file: Pick<ArtifactView, "kind" | "name">): PieceKind | null {
  const kind: string = file.kind;
  if (!KNOWN.has(kind)) return "other";
  if (!SHOWN.has(kind)) return null;
  if (kind === "image") return "picture";
  if (kind === "video") return "video";
  if (kind === "canvas") return "canvas";
  if (kind === "office") {
    if (DECKS.test(file.name)) return "deck";
    if (SHEETS.test(file.name)) return "sheet";
  }
  return "document";
}

/** A make's kind as its files are: "any" takes any of them. */
const fits = (made: MadeHere, kind: PieceKind) => made.kind === "any" || made.kind === kind;

const msOf = (file: ArtifactView) => file.created_at * 1000;

export function piecesFrom(files: readonly ArtifactView[], madeHere: readonly MadeHere[]): Piece[] {
  const bySession = new Map<string, MadeHere>();
  // The newest record for a chat wins (two makes cannot share a chat; a record does once).
  for (const made of [...madeHere].reverse()) if (made.session) bySession.set(made.session, made);
  const grouped = new Map<
    string,
    { id: string; made: MadeHere | null; kind: PieceKind; files: ArtifactView[] }
  >();
  const pieces: Piece[] = [];
  for (const file of files) {
    const kind = pieceKindOf(file);
    if (!kind) continue;
    const found = bySession.get(chatOf(file));
    const made = found && fits(found, kind) ? found : null;
    // A Doc or Canvas changed in another chat is still the one the box made.
    const key = file.version_of
      ? `of:${file.version_of}`
      : made
        ? `${made.id}:${kind}`
        : `${chatOf(file)}/${file.name}`;
    const group = grouped.get(key) ?? { id: key, made, kind, files: [] };
    group.made ??= made;
    group.files.push(file);
    grouped.set(key, group);
  }
  for (const group of grouped.values()) {
    const versions = [...group.files].sort((a, b) => b.created_at - a.created_at);
    const face = versions[0];
    const first = versions.at(-1);
    if (!face || !first) continue;
    // A file saved again keeps its first save's id, so a piece left open stays open.
    const id = group.made || face.version_of ? group.id : first.id;
    // A make of one kind is one piece; Anything's files of different kinds are one each.
    pieces.push({ id, kind: group.kind, versions, made: group.made, at: msOf(face) });
  }
  return pieces.sort((a, b) => b.at - a.at);
}

/** The makes that have no file yet: their tiles lead the grid, newest first. */
export function waitingMakes(
  madeHere: readonly MadeHere[],
  files: readonly ArtifactView[],
): MadeHere[] {
  return madeHere
    .filter(
      (made) =>
        !files.some((file) => {
          const kind = pieceKindOf(file);
          return chatOf(file) === made.session && !!kind && fits(made, kind);
        }),
    )
    .sort((a, b) => b.startedAt - a.startedAt);
}

export type Filter = "all" | "picture" | "deck" | "document" | "sheet" | "canvas";

/** The control's segments in order: All, Pictures, Decks, then More's Documents, Sheets and
 * Canvases. */
export const FILTERS: readonly { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "picture", label: "Pictures" },
  { key: "deck", label: "Decks" },
  { key: "document", label: "Documents" },
  { key: "sheet", label: "Sheets" },
  { key: "canvas", label: "Canvases" },
];

/** The segments offered: a kind with no pieces is not; with pieces of one kind only, none at all
 * (the control is not drawn). */
export function filtersFor(pieces: readonly Piece[]): readonly { key: Filter; label: string }[] {
  const kinds = new Set(pieces.map((piece) => piece.kind));
  if (kinds.size < 2) return [];
  return FILTERS.filter((filter) => filter.key === "all" || kinds.has(filter.key));
}

export const filtered = (pieces: readonly Piece[], filter: Filter): Piece[] =>
  filter === "all" ? [...pieces] : pieces.filter((piece) => piece.kind === filter);

/** With more than this many pieces, Earlier is split by month and the search field shows. */
export const MANY_PIECES = 60;

export interface Shelf {
  label: string;
  pieces: Piece[];
}

const MONTH = new Intl.DateTimeFormat("en-US", { month: "long" });
const MONTH_YEAR = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" });

/** Today and Earlier, on the user's own clock; with more than 60, Earlier by month ("October"; a
 * month of another year carries it). */
export function shelvesOf(pieces: readonly Piece[], now: number, many = false): Shelf[] {
  const today = dayKeyOf(now);
  const year = new Date(now).getFullYear();
  const shelves: Shelf[] = [];
  const shelf = (label: string) => {
    let found = shelves.find((one) => one.label === label);
    if (!found) {
      found = { label, pieces: [] };
      shelves.push(found);
    }
    return found;
  };
  for (const piece of pieces) {
    if (dayKeyOf(piece.at) === today) {
      shelf("Today").pieces.push(piece);
      continue;
    }
    if (!many) {
      shelf("Earlier").pieces.push(piece);
      continue;
    }
    const date = new Date(piece.at);
    shelf((date.getFullYear() === year ? MONTH : MONTH_YEAR).format(date)).pieces.push(piece);
  }
  return shelves;
}

/** Pieces whose name or asked-for words hold every word typed. */
export function searched(pieces: readonly Piece[], words: string): Piece[] {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  if (!wanted.length) return [...pieces];
  return pieces.filter((piece) => {
    const said = `${piece.versions[0]?.name ?? ""} ${piece.made?.words ?? ""}`.toLowerCase();
    return wanted.every((word) => said.includes(word));
  });
}

/** Largest first, for Manage. */
export const bySize = (pieces: readonly Piece[]): Piece[] =>
  [...pieces].sort((a, b) => (b.versions[0]?.size ?? 0) - (a.versions[0]?.size ?? 0));

/** A file's name without its ending: "Acme renewal.pptx" is "Acme renewal". */
/** The two endings a name drops whole, as the engine's `title_of` does
 * (atlas/store/published_files.py): a Doc's and a Canvas's. */
const WHOLE_ENDINGS = [".doc.md", ".canvas.tsx"] as const;

/** A file's name as its piece's title: `Plan.doc.md` is `Plan`, `Pipeline.canvas.tsx` is
 * `Pipeline`, `Deck.pptx` is `Deck`; a name that is only an ending stays as it is. */
export function titleOf(name: string): string {
  for (const ending of WHOLE_ENDINGS)
    if (name.toLowerCase().endsWith(ending)) return name.slice(0, -ending.length) || name;
  return name.replace(/\.[A-Za-z0-9]{1,6}$/, "") || name;
}
