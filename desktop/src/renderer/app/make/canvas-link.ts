// Helpers for deep-linking Canvas artifacts back into Work ▸ Make.
import type { ArtifactView } from "../../../contract/generated";

export interface CanvasPieceRef {
  file: ArtifactView;
  pieceId: string;
}

/** Computes the canonical Make piece id for a Canvas file or OpenFile record. */
export function canvasPieceId(file: { id: string; version_of?: string | null }): string {
  return file.version_of ? `of:${file.version_of}` : file.id;
}

/** Returns the first Canvas artifact and its Make piece id for a work or approval card. */
export function canvasPieceOf(
  files: readonly ArtifactView[] | null | undefined,
): CanvasPieceRef | null {
  const file = files?.find((item) => item.kind === "canvas");
  if (!file) return null;
  return { file, pieceId: canvasPieceId(file) };
}
