// What other places use of Make: the command menu's `Made` group and an area board's tile.
export { MADE_GROUP, type MadeRow, openPiece, piecesForPalette } from "./palette";
export { type CanvasPieceRef, canvasPieceId, canvasPieceOf } from "./canvas-link";
export {
  AT_REST,
  CELL,
  COVER_AT_REST,
  CoverGlyph,
  type CoverKind,
  GRID,
  PieceTile,
} from "./PieceTile";
export { type Piece, pieceKindOf, piecesFrom, titleOf } from "./pieces";
export { MAKE_PROMPTS, versionsWords } from "./make-words";
export { CloseKey } from "./CloseKey";
