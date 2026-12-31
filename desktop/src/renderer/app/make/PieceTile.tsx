// One piece in Make's gallery: its picture, or its cover (Cover.tsx), on a tray, with one line
// under it.
import { type ReactNode, useState } from "react";
import { openFile, useFilesApi } from "../../api/published-files";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { agoOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { downloadFile } from "../files/download";
import { sizeOf } from "../files/file-words";
import { CoverFoot, CoverWhen, TRAY } from "./Cover";
import { FileCover } from "./FileCover";
import { KIND_MARK } from "./kinds";
import { MAKE_WORDS, PIECE_KIND_WORD, versionShort } from "./make-words";
import { type Piece, titleOf } from "./pieces";

/** Make's grid of tiles, which the area boards share. */
export const GRID =
  "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-x-4 gap-y-3 p-0";
export const CELL = "aspect-[4/3] w-full overflow-hidden rounded-[10px]";
export const COVER_AT_REST = "shadow-(--shadow-card)";

export function PieceTile({
  piece,
  now,
  showSize,
  onOpen,
  arrived = false,
  pinned = false,
  onTogglePin,
}: {
  piece: Piece;
  now: number;
  showSize: boolean;
  onOpen: (piece: Piece) => void;
  arrived?: boolean;
  pinned?: boolean;
  onTogglePin?: () => void;
}) {
  const filesApi = useFilesApi();
  const face = piece.versions[0];
  const [saving, setSaving] = useState(false);
  if (!face) return null;
  const title = titleOf(face.name);
  const age = agoOf(face.created_at * 1000, new Date(now));
  const versionTag = versionShort(piece.versions.length);
  const when = [age, showSize && face.size ? sizeOf(face.size) : null].filter(Boolean).join(" · ");
  const download = async () => {
    setSaving(true);
    await downloadFile(filesApi, openFile(face));
    setSaving(false);
  };
  return (
    <li
      data-arrived={arrived || undefined}
      className={cn(
        "group/tile relative flex min-w-0 flex-col [contain-intrinsic-size:auto_200px] [content-visibility:auto] [overflow-clip-margin:8px]",
        arrived && "animate-open motion-reduce:animate-none",
      )}
    >
      <button
        type="button"
        {...ROVING_ROW}
        data-piece={piece.id}
        aria-label={`${face.name}, ${age}`}
        aria-description={[PIECE_KIND_WORD[piece.kind], piece.made?.words]
          .filter(Boolean)
          .join(", ")}
        onClick={() => onOpen(piece)}
        className="group block w-full rounded-[14px] text-left outline-offset-2"
      >
        <span className={TRAY} data-tile-cell="">
          <FileCover file={face} kind={piece.kind} title={title} />
          {versionTag && (
            <span
              data-version-badge=""
              className="absolute top-2 left-2 rounded-[6px] bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-card)"
            >
              {versionTag}
            </span>
          )}
          <CoverWhen>{when}</CoverWhen>
        </span>
        <CoverFoot icon={KIND_MARK[piece.kind]} title={title} />
      </button>
      <span className="absolute top-2 right-2 z-10 flex items-center gap-1">
        <span className="opacity-0 transition-opacity duration-150 group-focus-within/tile:opacity-100 group-hover/tile:opacity-100">
          <Button
            type="button"
            variant="quiet"
            size="icon-xs"
            disabled={saving}
            aria-label={MAKE_WORDS.download}
            title={MAKE_WORDS.download}
            onClick={() => void download()}
          >
            <Icon name="download" size="xs" />
          </Button>
        </span>
        {onTogglePin && (
          <span
            className={cn(
              "transition-opacity duration-150",
              pinned
                ? "opacity-100"
                : "opacity-0 group-focus-within/tile:opacity-100 group-hover/tile:opacity-100",
            )}
          >
            <Button
              type="button"
              variant={pinned ? "primary" : "quiet"}
              size="icon-xs"
              aria-label={pinned ? MAKE_WORDS.unpinItem : MAKE_WORDS.pinItem}
              aria-pressed={pinned}
              title={pinned ? MAKE_WORDS.unpinItem : MAKE_WORDS.pinItem}
              onClick={(event) => {
                event.stopPropagation();
                onTogglePin();
              }}
            >
              <Icon name="pin" size="xs" />
            </Button>
          </span>
        )}
      </span>
    </li>
  );
}

export type CoverKind = Piece["kind"] | "list";

const COVER_GLYPH: Readonly<Record<CoverKind, IconName>> = { ...KIND_MARK, list: "people" };

export function CoverGlyph({ kind }: { kind: CoverKind }) {
  return (
    <span
      data-tile-visual=""
      data-cover-mark=""
      data-cover-glyph={COVER_GLYPH[kind]}
      className="inline-flex text-ink-3"
    >
      <Icon name={COVER_GLYPH[kind]} size="l" />
    </span>
  );
}

export function TileCell({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn(CELL, "relative block rounded-[14px]", className)}>{children}</span>;
}
