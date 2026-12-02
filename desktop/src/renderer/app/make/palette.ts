// Make's pieces as the command menu finds them (FIX-SPEC-R6 S18, PO): a group `Made`, five at
// most, newest first, by name or what was asked; Return opens the piece on Make. Read from what
// the window already holds (the gallery's read and the made-here record), never asked of the
// engine as the user types. Builder A adds the group to `palette-sources.ts`.
import type { QueryClient } from "@tanstack/react-query";
import type { ArtifactView } from "../../../contract/generated";
import { ALL_PUBLISHED_KEY, type AllPublished } from "../../api/published-files";
import type { Navigator } from "../../store/nav";
import { MADE_HERE_KEY, type MadeHere } from "./made-here";
import { piecesFrom, searched, titleOf } from "./pieces";

/** The menu group's name. */
export const MADE_GROUP = "Made";
const MOST = 5;

export interface MadeRow {
  /** The piece's id on Make. */
  id: string;
  /** Its name: its newest file's, without the ending. */
  name: string;
}

/** The pieces the typed words find, newest first, five at most; none for no words. */
export function piecesForPalette(
  queries: QueryClient,
  words: string,
  files: readonly ArtifactView[] = queries.getQueryData<AllPublished>(ALL_PUBLISHED_KEY)?.files ??
    [],
): MadeRow[] {
  if (!words.trim()) return [];
  const made = queries.getQueryData<MadeHere[]>(MADE_HERE_KEY) ?? [];
  return searched(piecesFrom(files, made), words)
    .slice(0, MOST)
    .flatMap((piece) => {
      const face = piece.versions[0];
      return face ? [{ id: piece.id, name: titleOf(face.name) }] : [];
    });
}

/** Opens a piece on Make, as a tile's Return does. */
export function openPiece(navigator: Navigator, id: string): void {
  navigator.go("make");
  navigator.remember({ piece: id });
}
