// What other places use of Make: the command menu's `Made` group and an area board's tile.
export { MADE_GROUP, type MadeRow, openPiece, piecesForPalette } from "./palette";
export { canvasPieceId, canvasPieceOf } from "./canvas-link";
export { CELL, COVER_AT_REST, CoverGlyph, type CoverKind, GRID, PieceTile } from "./PieceTile";
export { sheetQuery } from "./sheet-peek";
export { pinIdsOf, type Piece, pieceKindOf, piecesFrom, titleOf } from "./pieces";
export { type Project, projectsOf, siteFileIds } from "./sites/projects";
export { appFacts } from "./sites/app-facts";
export { MAKE_PROMPTS, PIECE_KIND_WORD, versionsWords } from "./make-words";
export { KIND_MARK } from "./kinds";
export { StartCard } from "./StartCard";
export { useMadeHere } from "./made-here";
export {
  BesideGroup,
  BesidePieces,
  BesideRow,
  WithBeside,
  type Lookable,
  type Letters,
  lettered,
  lightOf,
  PieceArt,
  QuickLook,
  RATIOS,
  shapeOf,
  Shelf,
  ShelfPiece,
  ShelfRows,
  type Source,
  useLook,
} from "./shelf";
