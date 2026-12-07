// What other places use of Make: the command menu's `Made` group and an area board's tile.
export { MADE_GROUP, type MadeRow, openPiece, piecesForPalette } from "./palette";
export {
  AT_REST,
  CELL,
  COVER_AT_REST,
  COVER_INSET,
  CoverGlyph,
  type CoverKind,
  coverLines,
  GRID,
  PieceTile,
} from "./PieceTile";
export { type Piece, pieceKindOf, piecesFrom, titleOf } from "./pieces";
export { versionsWords } from "./make-words";
export { CloseKey } from "./CloseKey";
