// One of the newest pieces on Make's shelf: itself, its name under it, its keys while the hand is
// on it.
import { useState } from "react";
import { openFile, useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { agoIn } from "../../lib/shelf-days";
import { cn } from "../../lib/utils";
import { downloadFile } from "../files/download";
import { fileWord } from "../files/file-words";
import { KIND_MARK } from "./kinds";
import { MAKE_WORDS, PIECE_KIND_WORD, versionShort } from "./make-words";
import { type Piece, titleOf } from "./pieces";
import { type Lookable, ShelfPiece } from "./shelf";

const ON_HOVER =
  "opacity-0 transition-opacity duration-150 group-focus-within/item:opacity-100 group-data-held/item:opacity-100";

/** A piece as the quick look shows it. */
export const lookOf = (piece: Piece, now: number, zone: string | undefined): Lookable => ({
  id: piece.id,
  title: titleOf(piece.versions[0]?.name ?? ""),
  icon: KIND_MARK[piece.kind],
  word: fileWord(piece.versions[0]?.name ?? ""),
  source: { as: "file", kind: piece.kind, versions: piece.versions },
  facts: [PIECE_KIND_WORD[piece.kind], agoIn(piece.at, now, zone)],
});

export function RecentPiece({
  piece,
  now,
  zone,
  arrived,
  pinned,
  lifted,
  onOpen,
  onLook,
  onTogglePin,
}: {
  piece: Piece;
  now: number;
  zone: string | undefined;
  /** It was being made on this page a moment ago. */
  arrived: boolean;
  pinned: boolean;
  lifted: boolean;
  onOpen: (piece: Piece) => void;
  onLook: () => void;
  onTogglePin: () => void;
}) {
  const face = piece.versions[0];
  if (!face) return null;
  const look = lookOf(piece, now, zone);
  const age = agoIn(face.created_at * 1000, now, zone);
  const version = versionShort(piece.versions.length);
  const pin = pinned ? MAKE_WORDS.unpinItem : MAKE_WORDS.pinItem;
  return (
    <ShelfPiece
      source={look.source}
      icon={look.icon}
      title={look.title}
      word={look.word}
      letters={{ p: onTogglePin }}
      label={`${face.name}, ${age}`}
      description={[PIECE_KIND_WORD[piece.kind], piece.made?.words].filter(Boolean).join(", ")}
      lifted={lifted}
      onOpen={() => onOpen(piece)}
      className={arrived ? "animate-open motion-reduce:animate-none" : undefined}
      button={{ "data-piece": piece.id }}
      data={{ "data-look": piece.id, ...(arrived && { "data-arrived": "" }) }}
      mark={
        version && (
          <span
            data-version-badge=""
            className="absolute top-2 left-2 rounded-[6px] bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-card)"
          >
            {version}
          </span>
        )
      }
      keys={
        <span className="absolute right-2 bottom-[calc(var(--name)+8px)] z-10 flex gap-1">
          <DownloadKey piece={piece} />
          <span className={ON_HOVER}>
            <Button
              type="button"
              variant="quiet"
              size="icon-xs"
              tabIndex={-1}
              aria-label={`Look at ${look.title}`}
              title="Look (Space)"
              onClick={onLook}
            >
              <Icon name="eye" size="xs" />
            </Button>
          </span>
          <span className={cn(!pinned && ON_HOVER)}>
            <Button
              type="button"
              variant="quiet"
              size="icon-xs"
              tabIndex={-1}
              aria-label={pin}
              aria-pressed={pinned}
              title={pin}
              onClick={onTogglePin}
            >
              <Icon name="pin" size="xs" solid={pinned} />
            </Button>
          </span>
        </span>
      }
    />
  );
}

function DownloadKey({ piece }: { piece: Piece }) {
  const files = useFilesApi();
  const [saving, setSaving] = useState(false);
  const face = piece.versions[0];
  if (!face) return null;
  const download = async () => {
    setSaving(true);
    await downloadFile(files, openFile(face));
    setSaving(false);
  };
  return (
    <span className={ON_HOVER}>
      <Button
        type="button"
        variant="quiet"
        size="icon-xs"
        tabIndex={-1}
        disabled={saving}
        aria-label={MAKE_WORDS.download}
        title={MAKE_WORDS.download}
        onClick={() => void download()}
      >
        <Icon name="download" size="xs" />
      </Button>
    </span>
  );
}
