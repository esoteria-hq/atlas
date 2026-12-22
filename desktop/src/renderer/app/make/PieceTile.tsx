// One piece in Make's gallery: a clean two-tone paper cover, or a full-bleed picture card with an
// integrated paper footer.
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { openFile, useFilesApi } from "../../api/published-files";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { agoOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { downloadFile } from "../files/download";
import { sizeOf } from "../files/file-words";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { KIND_MARK } from "./kinds";
import { MAKE_WORDS, PIECE_KIND_WORD, versionShort } from "./make-words";
import { type Piece, titleOf } from "./pieces";

/** Make's grid of tiles, which the area boards share. */
export const GRID = "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4 p-0";
export const CELL = "aspect-[4/3] w-full overflow-hidden rounded-[10px]";
const COVER_CELL = CELL;
export const AT_REST = "shadow-(--shadow-line)";
export const COVER_AT_REST = "shadow-(--shadow-card)";

type MaybeThumbnail = ArtifactView & { thumbnail?: unknown };
const thumbnailOf = (file: MaybeThumbnail): string | null =>
  typeof file.thumbnail === "string" && file.thumbnail ? file.thumbnail : null;

function useNearView(ref: { current: Element | null }): boolean {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(([entry]) => entry?.isIntersecting && setNear(true), {
      root: el.closest("main"),
      rootMargin: "100% 0px",
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [ref]);
  return near;
}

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
  const [pointer, setPointer] = useState(false);
  const [focused, setFocused] = useState(false);
  const [saving, setSaving] = useState(false);
  if (!face) return null;
  const raised = pointer || focused;
  const title = titleOf(face.name);
  const age = agoOf(face.created_at * 1000, new Date(now));
  const versionTag = versionShort(piece.versions.length);
  const sizeLabel = face.size ? sizeOf(face.size) : null;
  const meta = [age, showSize ? sizeLabel : null].filter(Boolean).join(" · ");
  const pictureMeta = [PIECE_KIND_WORD.picture, age, showSize ? sizeLabel : null]
    .filter(Boolean)
    .join(" · ");
  const isPicture = piece.kind === "picture";
  const download = async () => {
    setSaving(true);
    await downloadFile(filesApi, openFile(face));
    setSaving(false);
  };
  return (
    <li
      data-arrived={arrived || undefined}
      className={cn(
        "group/tile relative flex min-w-0 flex-col [contain-intrinsic-size:auto_190px] [content-visibility:auto] [overflow-clip-margin:8px]",
        arrived && "animate-open motion-reduce:animate-none",
      )}
    >
      <button
        type="button"
        {...ROVING_ROW}
        data-piece={piece.id}
        aria-label={`${face.name}, ${age}`}
        aria-description={piece.made?.words}
        onClick={() => onOpen(piece)}
        onPointerEnter={() => setPointer(true)}
        onPointerLeave={() => setPointer(false)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="block w-full rounded-[10px] text-left outline-offset-2"
      >
        <span
          className={cn(COVER_CELL, "group/cell relative block", raised ? "raise" : COVER_AT_REST)}
          data-tile-cell=""
        >
          {isPicture ? (
            <PictureCard
              file={face}
              title={title}
              meta={pictureMeta}
              fallbackMeta={meta}
              versionTag={versionTag}
            />
          ) : thumbnailOf(face) ? (
            <span className="relative block size-full">
              <img
                alt=""
                data-tile-visual=""
                src={`data:image/png;base64,${thumbnailOf(face)}`}
                className="size-full bg-paper-3 object-cover"
              />
              {(piece.kind === "video" || piece.kind === "audio") && (
                <span
                  aria-hidden="true"
                  data-media-badge={piece.kind}
                  className="absolute right-2.5 bottom-2.5 flex size-7 items-center justify-center rounded-full bg-paper-2 text-ink shadow-(--shadow-line)"
                >
                  <Icon name={KIND_MARK[piece.kind]} size="xs" />
                </span>
              )}
            </span>
          ) : (
            <PaperCover kind={piece.kind} title={title} meta={meta} versionTag={versionTag} />
          )}
        </span>
      </button>
      <span className="absolute right-2.5 bottom-2 z-10 flex items-center gap-1">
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
      </span>
    </li>
  );
}

function PaperCover({
  kind,
  title,
  meta,
  versionTag,
}: {
  kind: Piece["kind"];
  title: string;
  meta: string;
  versionTag: string | null;
}) {
  const isMedia = kind === "video" || kind === "audio";
  return (
    <span data-cover="" data-tile-visual="" className="flex size-full flex-col bg-paper-2">
      <span
        data-cover-band=""
        className="flex flex-none items-center justify-between gap-2 border-b border-hair-2 bg-paper px-3.5 py-2.5"
      >
        <span className="inline-flex min-w-0 items-center gap-1.5 text-faint font-medium text-ink-2">
          <Icon name={KIND_MARK[kind]} size="xs" className="size-3.5 flex-none text-ink-2" />
          <span className="truncate">{PIECE_KIND_WORD[kind]}</span>
        </span>
        {versionTag ? (
          <span
            data-version-badge=""
            className="flex-none rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink-3 shadow-(--shadow-line)"
          >
            {versionTag}
          </span>
        ) : isMedia ? (
          <span
            aria-hidden="true"
            data-media-badge={kind}
            className="flex size-5 flex-none items-center justify-center rounded-full bg-paper-2 text-ink-2 shadow-(--shadow-line)"
          >
            <Icon name={KIND_MARK[kind]} size="xs" className="size-3" />
          </span>
        ) : null}
      </span>
      <span className="flex min-h-0 flex-1 flex-col justify-between gap-2 px-3.5 py-3">
        <span className="line-clamp-2 text-row font-medium text-ink [overflow-wrap:anywhere]">
          {title}
        </span>
        <CoverArt kind={kind} />
        <span className="truncate text-faint text-ink-3 group-focus-within/tile:pr-8 group-hover/tile:pr-8">
          {meta}
        </span>
      </span>
    </span>
  );
}

const BAR = "rounded-full bg-hair";
const WAVE = [34, 62, 100, 72, 44, 86, 58, 30, 66, 92, 50, 28] as const;

/** A small drawing of the kind of thing it is, so a cover without a picture still reads at a
 * glance: a page's lines, a slide, a sheet's cells, a canvas's blocks, a clip, a sound. */
export function CoverArt({ kind }: { kind: Piece["kind"] }) {
  return (
    <span
      aria-hidden="true"
      data-cover-art={kind}
      className="flex min-h-0 flex-1 items-center overflow-hidden"
    >
      {kind === "sheet" ? (
        <span className="grid w-full grid-cols-4 gap-px overflow-hidden rounded-[4px] bg-hair-2 p-px">
          {Array.from({ length: 12 }, (_, i) => (
            <span key={i} className={cn("h-2.5", i < 4 ? "bg-paper-3" : "bg-paper-2")} />
          ))}
        </span>
      ) : kind === "deck" || kind === "video" ? (
        <span className="flex aspect-video h-full max-h-14 flex-col justify-center gap-1.5 rounded-[4px] bg-paper px-2.5 shadow-(--shadow-line)">
          {kind === "video" ? (
            <Icon name="play" size="s" className="self-center text-ink-3" />
          ) : (
            <>
              <span className={cn(BAR, "h-1.5 w-3/5")} />
              <span className={cn(BAR, "h-1 w-4/5")} />
              <span className={cn(BAR, "h-1 w-1/2")} />
            </>
          )}
        </span>
      ) : kind === "canvas" ? (
        <span className="grid h-full max-h-14 w-full grid-cols-3 gap-1.5">
          <span className="col-span-2 rounded-[4px] bg-paper-3" />
          <span className="rounded-[4px] bg-paper-3" />
          <span className="rounded-[4px] bg-paper-3" />
          <span className="col-span-2 rounded-[4px] bg-paper-3" />
        </span>
      ) : kind === "audio" ? (
        <span className="flex h-8 items-center gap-1">
          {WAVE.map((height, i) => (
            <span key={i} className="w-1 rounded-full bg-ink-4" style={{ height: `${height}%` }} />
          ))}
        </span>
      ) : (
        <span className="flex w-full flex-col gap-1.5">
          <span className={cn(BAR, "h-1 w-[92%]")} />
          <span className={cn(BAR, "h-1 w-[78%]")} />
          <span className={cn(BAR, "h-1 w-[86%]")} />
          <span className={cn(BAR, "h-1 w-[46%]")} />
        </span>
      )}
    </span>
  );
}

function PictureCard({
  file,
  title,
  meta,
  fallbackMeta,
  versionTag,
}: {
  file: ArtifactView;
  title: string;
  meta: string;
  fallbackMeta: string;
  versionTag: string | null;
}) {
  const filesApi = useFilesApi();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const { attach, bytes, failed } = usePicture(
    near
      ? viewedPicture(filesApi, { id: file.id, name: file.name, mediaType: file.media_type })
      : null,
  );
  if (failed)
    return <PaperCover kind="picture" title={title} meta={fallbackMeta} versionTag={versionTag} />;
  return (
    <span data-picture-card="" className="flex size-full flex-col bg-paper-2">
      <span
        ref={box}
        data-tile-visual=""
        data-tile-waiting={bytes ? undefined : ""}
        className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-paper-3"
      >
        {bytes && (
          <img
            ref={attach}
            alt=""
            loading="lazy"
            data-piece-picture=""
            className="size-full object-cover"
          />
        )}
        <span
          aria-hidden="true"
          data-picture-ring=""
          className="pointer-events-none absolute inset-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
        />
        {versionTag && (
          <span
            data-version-badge=""
            className="absolute top-2 right-2 rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-line)"
          >
            {versionTag}
          </span>
        )}
      </span>
      <span
        data-tile-caption=""
        className="flex flex-none flex-col gap-0.5 border-t border-hair-2 bg-paper-2 px-3.5 py-2.5"
      >
        <span className="truncate text-body font-medium text-ink">{title}</span>
        <span className="truncate text-faint text-ink-3 group-focus-within/tile:pr-8 group-hover/tile:pr-8">
          {meta}
        </span>
      </span>
    </span>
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
  return <span className={cn(COVER_CELL, "relative block", className)}>{children}</span>;
}
