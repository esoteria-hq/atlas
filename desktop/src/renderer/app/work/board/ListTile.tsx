// A list shown as itself (FIX-SPEC-AREAS 4.2, A-R13): a sheet Atlas published, its first three rows
// by its first three columns as a small grid, the first row medium, each cell cut with an ellipsis.
// The meta row: the grid mark, `N rows` (`N+ rows` when the sheet was cut), its age. Raised: its
// age and its versions, as Make's tile says them. It opens as Make opens a piece. The sheet's cells
// are read only once the tile is within a screen of view (Make's near-view rule), and kept.
// Today a list is a published sheet whose chat is a campaign's or was started on Sales; with areas
// ask 4 (V66) it is Atlas's own list object.
import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { type AtlasSources, useSources } from "../../../api/sources";
import { Icon } from "../../../components/icon";
import { agoOf } from "../../../lib/time";
import { useNearView } from "../../../lib/use-near-view";
import { cn } from "../../../lib/utils";
import { versionsWords } from "../../make";
import { type Piece, titleOf } from "../../make";
import { rowsWords } from "./board-words";
import { BoardTile, CoverFace, PeekFace, WaitingFace } from "./Tile";

/** The peek's size: three rows by three columns. */
export const PEEK_ROWS = 3;
export const PEEK_COLUMNS = 3;

/** A sheet as the peek needs it. */
export interface PeekSheet {
  rows: string[][];
  truncated: boolean;
}

/** The first `PEEK_ROWS` rows by `PEEK_COLUMNS` columns. */
export const peekOf = (rows: readonly (readonly string[])[]): string[][] =>
  rows.slice(0, PEEK_ROWS).map((row) => row.slice(0, PEEK_COLUMNS).map((cell) => cell ?? ""));

/** A sheet's rows, from the engine (`artifact.sheets`). A CSV the engine keeps as text may answer
 * none: then the tile is a cover (RULINGS-AREAS S-27 (3)); the desktop parses nothing here. */
export const sheetQuery = (sources: Pick<AtlasSources, "fileSheets">, id: string) => ({
  queryKey: ["board-sheet", id] as const,
  queryFn: async (): Promise<PeekSheet | null> => {
    const { sheets } = await sources.fileSheets(id);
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
  const sources = useSources();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const face = piece.versions[0];
  const read = useQuery({
    ...sheetQuery(sources, face?.id ?? ""),
    enabled: near && !!face,
  });
  if (!face) return null;
  const title = titleOf(face.name);
  const age = agoOf(face.created_at * 1000, new Date(now));
  const sheet = read.data ?? null;
  const rows = sheet ? peekOf(sheet.rows) : [];
  // No empty peek (E-3): the peek and its count appear only with real rows. Until the read answers,
  // the title and its room (M-21); Make's cover only once it answered with no rows or failed.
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
          // No empty peek (E-3): the peek and its count appear only with real rows. Until the read
          // answers, the title and its room (M-21); Make's cover only once it answered with no rows
          // or failed.
          <CoverFace title={title} kind="list" meta={<span>{age}</span>} />
        )}
      </span>
    </BoardTile>
  );
}
