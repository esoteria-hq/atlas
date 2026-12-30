// Make's pieces as the command menu finds them, from what the window already holds.
import type { QueryClient } from "@tanstack/react-query";
import type { ArtifactView } from "../../../contract/generated";
import { ALL_PUBLISHED_KEY, type AllPublished } from "../../api/published-files";
import type { Navigator } from "../../store/nav";
import { MADE_HERE_KEY, type MadeHere } from "./made-here";
import { piecesFrom, searched, titleOf } from "./pieces";

export const MADE_GROUP = "Library";
const MOST = 5;

export interface MadeRow {
  id: string;
  name: string;
}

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

/** `from`: the page it is opened from, which closing it goes back to. */
export function openPiece(navigator: Navigator, id: string, from?: "library"): void {
  navigator.go("make");
  navigator.remember({ piece: id, from: from ?? "", ...(from && { under: from }) });
}
