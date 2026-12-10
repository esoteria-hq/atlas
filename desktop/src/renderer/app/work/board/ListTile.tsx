// A list shown as itself: a sheet Atlas published, its first three rows by its first three columns
// as a small grid, the first row medium, each cell cut with an ellipsis. The meta row: the grid
// mark, `N rows` (`N+ rows` when the sheet was cut), its age. Raised: its age and its versions, as
// Make's tile says them. It opens as Make opens a piece. The sheet's cells are read only once the
// tile is within a screen of view (Make's near-view rule), and kept. A sheet Atlas published sits
// on `Lists` after the lists Atlas fills (`FilledListTile`).
import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import type { FilesApi } from "../../../api/files";
import { useFilesApi } from "../../../api/published-files";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { useNearView } from "../../../lib/use-near-view";
import { cn } from "../../../lib/utils";
import { versionsWords } from "../../make";
import { type Piece, titleOf } from "../../make";
import { rowsWords } from "./board-words";
import { BoardTile, CoverFace, PeekFace, WaitingFace } from "./Tile";

export const PEEK_ROWS = 3;
export const PEEK_COLUMNS = 3;

export interface PeekSheet {
  rows: string[][];
  truncated: boolean;
}

export const peekOf = (rows: readonly (readonly string[])[]): string[][] =>
  rows.slice(0, PEEK_ROWS).map((row) => row.slice(0, PEEK_COLUMNS).map((cell) => cell ?? ""));

/** A sheet's rows from the engine (`artifact.sheets`); a CSV kept as text may answer none. */
export const sheetQuery = (files: Pick<FilesApi, "fileSheets">, id: string) => ({
  queryKey: ["board-sheet", id] as const,
  queryFn: async (): Promise<PeekSheet | null> => {
    const { sheets } = await files.fileSheets(id);
    const first = sheets[0];
    return first ? { rows: first.rows, truncated: first.truncated } : null;
  },
  staleTime: 5 * 60_000,
});

export function ListTile({
  piece,
  now,
  onOpen,
}: {
  piece: Piece;
  now: number;
  onOpen: () => void;
}) {
  const files = useFilesApi();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const face = piece.versions[0];
  const read = useQuery({
    ...sheetQuery(files, face?.id ?? ""),
    enabled: near && !!face,
  });
  if (!face) return null;
  const title = titleOf(face.name);
  const age = agoOf(face.created_at * 1000, new Date(now));
  const sheet = read.data ?? null;
  const rows = sheet ? peekOf(sheet.rows) : [];
  const waiting = read.isPending;
  const count = rows.length > 0 && sheet ? rowsWords(sheet.rows.length, sheet.truncated) : null;
  const caption = [age, versionsWords(piece.versions.length)].filter(Boolean).join(" · ");
  return (
    <BoardTile
      tile="list"
      id={piece.id}
      label={count ? `${title}, ${count}` : title}
      description={caption}
      caption={caption}
      onOpen={onOpen}
    >
      <span ref={box} className="block size-full">
        {count ? (
          <PeekFace
            title={title}
            meta={
              <>
                <Icon name="grid" size="xs" className="size-3.5" />
                <span className="tabular-nums">{count}</span>
                <span>{age}</span>
              </>
            }
          >
            <span data-list-peek="" className="grid grid-cols-3 gap-x-2 gap-y-1">
              {rows.flatMap((row, r) =>
                row.map((cell, c) => (
                  <span
                    key={`${r}:${c}`}
                    className={cn(
                      "min-w-0 truncate",
                      r === 0 ? "font-medium text-ink" : "text-ink-2",
                    )}
                  >
                    {cell}
                  </span>
                )),
              )}
            </span>
          </PeekFace>
        ) : waiting ? (
          <WaitingFace title={title} />
        ) : (
          <CoverFace title={title} kind="list" meta={<span>{age}</span>} />
        )}
      </span>
    </BoardTile>
  );
}
