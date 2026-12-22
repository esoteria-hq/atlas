// What the gallery shows: Atlas's published files as pieces, each with its versions.
import { type ArtifactView, WHOLE_ENDINGS } from "../../../contract/generated";
import { chatOf } from "../../api/published-files";
import { dayKeyOf } from "../../lib/time";
import type { PieceKind } from "./kinds";
import type { MadeHere } from "./made-here";

export interface Piece {
  id: string;
  kind: PieceKind;
  versions: readonly ArtifactView[];
  made: MadeHere | null;
  at: number;
}

const DECKS = /\.(pptx?|key|odp)$/i;
const SHEETS = /\.(xlsx?|xlsm|csv|ods|numbers)$/i;
const AUDIO = /\.(mp3|wav|m4a|ogg|flac|aac)$/i;
const VIDEOS = /\.(mp4|mov|webm|m4v)$/i;
const SHOWN = new Set(["image", "office", "canvas", "doc", "pdf", "video", "audio"]);
const KNOWN = new Set([...SHOWN, "text", "markdown", "other"]);

export function pieceKindOf(file: Pick<ArtifactView, "kind" | "name">): PieceKind | null {
  const kind: string = file.kind;
  if (kind === "audio" || AUDIO.test(file.name)) return "audio";
  if (kind === "video" || (kind === "other" && VIDEOS.test(file.name))) return "video";
  if (!KNOWN.has(kind)) return "other";
  if (!SHOWN.has(kind)) return null;
  if (kind === "image") return "picture";
  if (kind === "canvas") return "canvas";
  if (kind === "office") {
    if (DECKS.test(file.name)) return "deck";
    if (SHEETS.test(file.name)) return "sheet";
  }
  return "document";
}

const fits = (made: MadeHere, kind: PieceKind) => made.kind === "any" || made.kind === kind;

const msOf = (file: ArtifactView) => file.created_at * 1000;

export function piecesFrom(files: readonly ArtifactView[], madeHere: readonly MadeHere[]): Piece[] {
  const bySession = new Map<string, MadeHere>();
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
    const id = group.made || face.version_of ? group.id : first.id;
    pieces.push({ id, kind: group.kind, versions, made: group.made, at: msOf(face) });
  }
  return pieces.sort((a, b) => b.at - a.at);
}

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

export type Filter =
  "all" | "picture" | "deck" | "document" | "sheet" | "canvas" | "video" | "audio";

export const FILTERS: readonly { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "picture", label: "Pictures" },
  { key: "deck", label: "Decks" },
  { key: "document", label: "Documents" },
  { key: "sheet", label: "Sheets" },
  { key: "canvas", label: "Canvases" },
  { key: "video", label: "Videos" },
  { key: "audio", label: "Audio" },
];

export function filtersFor(pieces: readonly Piece[]): readonly { key: Filter; label: string }[] {
  const kinds = new Set(pieces.map((piece) => piece.kind));
  if (kinds.size < 2) return [];
  return FILTERS.filter((filter) => filter.key === "all" || kinds.has(filter.key));
}

export const filtered = (pieces: readonly Piece[], filter: Filter): Piece[] =>
  filter === "all" ? [...pieces] : pieces.filter((piece) => piece.kind === filter);

export type AreaFilter = "all" | NonNullable<ArtifactView["area"]>;

const AREA_FILTER_ORDER: readonly AreaFilter[] = [
  "all",
  "sales",
  "marketing",
  "finance",
  "operations",
  "make",
];

const areaOfPiece = (piece: Piece): NonNullable<ArtifactView["area"]> | null =>
  piece.versions[0]?.area ?? null;

export function areaFiltersFor(pieces: readonly Piece[]): readonly AreaFilter[] {
  const areas = new Set<NonNullable<ArtifactView["area"]>>();
  let untagged = false;
  for (const piece of pieces) {
    const area = areaOfPiece(piece);
    if (area) areas.add(area);
    else untagged = true;
  }
  if (areas.size === 0 || (areas.size === 1 && !untagged)) return [];
  return AREA_FILTER_ORDER.filter((key) => key === "all" || areas.has(key));
}

export const filteredByArea = (pieces: readonly Piece[], area: AreaFilter): Piece[] =>
  area === "all" ? [...pieces] : pieces.filter((piece) => areaOfPiece(piece) === area);

export const MANY_PIECES = 60;

export interface Shelf {
  label: string;
  pieces: Piece[];
}

const MONTH = new Intl.DateTimeFormat("en-US", { month: "long" });
const MONTH_YEAR = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" });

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

export function searched(pieces: readonly Piece[], words: string): Piece[] {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  if (!wanted.length) return [...pieces];
  return pieces.filter((piece) => {
    const said = `${piece.versions[0]?.name ?? ""} ${piece.made?.words ?? ""}`.toLowerCase();
    return wanted.every((word) => said.includes(word));
  });
}

export const bySize = (pieces: readonly Piece[]): Piece[] =>
  [...pieces].sort((a, b) => (b.versions[0]?.size ?? 0) - (a.versions[0]?.size ?? 0));

export function titleOf(name: string): string {
  for (const ending of WHOLE_ENDINGS)
    if (name.toLowerCase().endsWith(ending)) return name.slice(0, -ending.length) || name;
  return name.replace(/\.[A-Za-z0-9]{1,6}$/, "") || name;
}

/** The piece one of whose versions is `id`, among every file Atlas published: the Library opens
 * files Make's own gallery leaves out. */
export function pieceHolding(files: readonly ArtifactView[], id: string): Piece | null {
  const file = files.find((one) => one.id === id || one.version_of === id);
  if (!file) return null;
  const chain = file.version_of ?? file.id;
  const same = (one: ArtifactView) =>
    one.id === chain ||
    one.version_of === chain ||
    (!one.version_of && !file.version_of && chatOf(one) === chatOf(file) && one.name === file.name);
  const versions = files.filter(same).sort((a, b) => b.created_at - a.created_at);
  return {
    id: chain,
    kind: pieceKindOf(file) ?? "other",
    versions,
    made: null,
    at: versions[0] ? msOf(versions[0]) : 0,
  };
}

/** The ids a piece may be pinned under: Make and the Library once each kept their own, so a pin
 * made on either is read on both. New pins are kept under the first. */
export function pinIdsOf(piece: Piece): string[] {
  const first = piece.versions.at(-1);
  const bare = [
    first?.version_of ?? first?.id ?? piece.id,
    piece.id,
    ...piece.versions.flatMap((one) =>
      one.version_of ? [one.id, one.version_of, `of:${one.version_of}`] : [one.id],
    ),
  ];
  return [...new Set([...bare, ...bare.map((id) => `piece:${id}`)])];
}
