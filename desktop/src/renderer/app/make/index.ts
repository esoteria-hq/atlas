// What other places use of Make (FIX-SPEC-R6 S18): the command menu's `Made` group.
export { MADE_GROUP, type MadeRow, openPiece, piecesForPalette } from "./palette";
// What an area's board shows of Make (FIX-SPEC-AREAS 4.2, RULINGS-AREAS S-3): Make's own tile,
// cell and edges, and how a published file becomes a piece. Read only: nothing here changes Make.
export {
  AT_REST,
  CELL,
  COVER_AT_REST,
  COVER_INSET,
  CoverGlyph,
  type CoverKind,
  coverLines,
  PieceTile,
} from "./PieceTile";
export { type Piece, pieceKindOf, piecesFrom, titleOf } from "./pieces";
export { versionsWords } from "./make-words";
export { CloseKey } from "./CloseKey";
