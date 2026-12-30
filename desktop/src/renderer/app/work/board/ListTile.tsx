// A list shown as itself: a sheet Atlas published, its first three rows by its first three columns
// as a small grid, the first row medium, each cell cut with an ellipsis. The meta row: the grid
// mark, `N rows` (`N+ rows` when the sheet was cut), its age. Raised: its age and its versions, as
// Make's tile says them. It opens as Make opens a piece. The sheet's cells are read only once the
// tile is within a screen of view (Make's near-view rule), and kept. A sheet Atlas published sits
// on `Lists` after the lists Atlas fills (`FilledListTile`).
import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { useFilesApi } from "../../../api/published-files";
import { Icon } from "../../../components/icon";
import { useRepZone } from "../../../api/settings";
import { useNearView } from "../../../lib/use-near-view";
import { cn } from "../../../lib/utils";
import { sheetQuery, versionsWords } from "../../make";
import { type Piece, titleOf } from "../../make";
import { rowsWords } from "./board-words";
import { BoardTile, CoverFace, PeekFace, WaitingFace } from "./Tile";
import { whenSaid } from "./when";

export const PEEK_ROWS = 3;
export const PEEK_COLUMNS = 3;

export const peekOf = (rows: readonly (readonly string[])[]): string[][] =>
  rows.slice(0, PEEK_ROWS).map((row) => row.slice(0, PEEK_COLUMNS).map((cell) => cell ?? ""));

export function ListTile({
  piece,
  now,
  onOpen,
}: {
  piece: Piece;
  now: number;
  onOpen: () => void;
}) {
  const zone = useRepZone();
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
  const age = whenSaid(face.created_at * 1000, now, zone);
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
      light="lake"
      onOpen={onOpen}
    >
      <span ref={box} className="block size-full">
        {count ? (
          <PeekFace
            title={title}
            meta={
              <>
                <Icon name="sheet" size="xs" className="size-3.5" />
                <span>{count}</span>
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
