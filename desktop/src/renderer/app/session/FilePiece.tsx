// A file among others in a reply: the piece itself, as the Library stands it on its shelf, its name
// and what it is under that, and its keys. The piece is the key that opens it.
import type { ReactNode } from "react";
import type { SessionFile } from "../../api/session-files";
import { cn } from "../../lib/utils";
import { fileWord } from "../files/file-words";
import { KIND_MARK, type Piece, PieceArt, pieceKindOf } from "../make";

/** What a file of this name and kind is as a piece; one read as plain words is a document. */
export const kindOfPiece = ({ kind, name }: Pick<SessionFile, "kind" | "name">): Piece["kind"] =>
  kind === "audio"
    ? "audio"
    : (pieceKindOf({ kind, name }) ?? (kind === "other" ? "other" : "document"));

/** How tall a piece stands in a chat. */
export const PIECE_PX = 132;

/** A file there is nothing to show of yet: its outline, and what kind it is. */
export const BlankPiece = ({ kind, name }: { kind: Piece["kind"]; name: string }) => (
  <PieceArt
    source={{ as: "blank", kind, leaf: { as: "bare" } }}
    icon={KIND_MARK[kind]}
    word={fileWord(name)}
    height={PIECE_PX}
  />
);

export function FilePiece({
  name,
  cover,
  said,
  more,
  waiting = false,
  open,
  keys,
  onAhead,
}: {
  name: string;
  cover: ReactNode;
  /** What it is, in one line. */
  said: string;
  more?: ReactNode;
  waiting?: boolean | undefined;
  /** What a press on its cover does; none for one that can't be opened. */
  open?: { word: string; on?: boolean | undefined; run: () => void } | undefined;
  keys?: ReactNode;
  /** The pointer or focus came to it. */
  onAhead?: (() => void) | undefined;
}) {
  return (
    <div
      role="group"
      aria-label={name}
      aria-busy={waiting || undefined}
      onPointerEnter={onAhead}
      onFocus={onAhead}
      className="flex w-min max-w-[272px] min-w-[128px] flex-col gap-3 not-first:ml-2"
    >
      {open ? (
        <button
          type="button"
          data-raw="tile"
          aria-label={open.word}
          title={open.word}
          aria-pressed={open.on}
          onClick={open.run}
          className={cn(
            "group w-max cursor-pointer rounded-[6px] text-left outline-offset-4",
            open.on && "ring-2 ring-ink ring-offset-2",
          )}
        >
          {cover}
        </button>
      ) : (
        <span className="w-max opacity-60">{cover}</span>
      )}
      <span className="flex min-w-0 items-start gap-1">
        <span className="flex min-w-0 flex-1 flex-col">
          <b title={name} className="truncate text-meta leading-[18px] font-medium">
            {name}
          </b>
          <span className="truncate text-faint leading-[17px] text-ink-3">{said}</span>
          {more}
        </span>
        {keys}
      </span>
    </div>
  );
}
