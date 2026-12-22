// One tile in the Unified Library: Brand v6.6 monochrome paper card with multi-select, synced pin,
// and a rich hover/focus preview popover.
import { useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { useFilesApi } from "../../api/published-files";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { agoOf } from "../../lib/time";
import { useNearView } from "../../lib/use-near-view";
import { cn } from "../../lib/utils";
import { sizeOf } from "../files/file-words";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { areaLabel } from "../work";
import { KIND_MARK } from "./kinds";
import type { LibraryItem } from "./library-items";
import { MAKE_WORDS, PIECE_KIND_WORD, versionShort } from "./make-words";
import { CELL, COVER_AT_REST } from "./PieceTile";
import type { Piece } from "./pieces";

function openExternalUrl(url: string): void {
  if (typeof window === "undefined") return;
  const links = Reflect.get(window, "atlas") as
    { links?: { open?: (u: string) => void } } | undefined;
  if (typeof links?.links?.open === "function") {
    links.links.open(url);
    return;
  }
  window.open(url, "_blank", "noopener,noreferrer");
}

function thumbnailSrc(raw: string): string {
  return raw.startsWith("data:") || raw.startsWith("http://") || raw.startsWith("https://")
    ? raw
    : `data:image/png;base64,${raw}`;
}

function iconForItem(item: LibraryItem): IconName {
  if (item.kind === "app") return "browser";
  if (item.kind === "link") return "link";
  return KIND_MARK[item.piece.kind];
}

function categoryForItem(item: LibraryItem): string {
  if (item.kind === "app") return "App";
  if (item.kind === "link") return "Link";
  return PIECE_KIND_WORD[item.piece.kind];
}

function sourceInfoOf(item: LibraryItem): string {
  if (item.kind === "app") return "Atlas app";
  if (item.kind === "link") return item.domain;
  const face = item.piece.versions[0];
  if (!face) return "Made by Atlas";
  if (face.drive_file) return `Saved in ${face.drive_file.app || "Drive"}`;
  if (face.area && face.area !== "make") return `${areaLabel(face.area)} workspace`;
  if (face.source_path) return face.source_path;
  return "Made by Atlas";
}

function metadataOf(item: LibraryItem): string {
  if (item.kind === "app") return item.subtitle;
  if (item.kind === "link") return `${categoryForItem(item)} · ${item.domain}`;
  const face = item.piece.versions[0];
  const size = face?.size ? sizeOf(face.size) : null;
  return [categoryForItem(item), size].filter(Boolean).join(" · ");
}

export function LibraryTile({
  item,
  now,
  pinned,
  selected,
  anySelected,
  onOpenPiece,
  onOpenApp,
  onTogglePin,
  onToggleSelect,
}: {
  item: LibraryItem;
  now: number;
  pinned: boolean;
  selected: boolean;
  anySelected: boolean;
  onOpenPiece: (piece: Piece) => void;
  onOpenApp: (siteName: string) => void;
  onTogglePin: () => void;
  onToggleSelect?: (() => void) | undefined;
}) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const raised = hovered || focused;
  const age = item.at > 0 ? agoOf(item.at, new Date(now)) : null;
  const downloadable = item.kind === "piece";
  const face = item.kind === "piece" ? item.piece.versions[0] : null;
  const versionTag = item.kind === "piece" ? versionShort(item.piece.versions.length) : null;
  const category = categoryForItem(item);
  const icon = iconForItem(item);
  const cardMeta = [age, item.kind === "link" ? item.domain : face?.size ? sizeOf(face.size) : null]
    .filter(Boolean)
    .join(" · ");

  const open = () => {
    if (item.kind === "piece") onOpenPiece(item.piece);
    else if (item.kind === "app") onOpenApp(item.siteName);
    else openExternalUrl(item.url);
  };

  return (
    <li
      data-library-item={item.id}
      data-library-tab={item.tab}
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
      }}
      className={cn("group/tile relative flex min-w-0 flex-col", raised && "z-20")}
    >
      <button
        type="button"
        {...ROVING_ROW}
        data-piece={item.kind === "piece" ? item.piece.id : undefined}
        data-site={item.kind === "app" ? item.siteName : undefined}
        aria-label={age ? `${item.title}, ${category}, ${age}` : `${item.title}, ${category}`}
        onClick={open}
        className="block w-full rounded-[10px] text-left outline-offset-2 focus-visible:outline-2 focus-visible:outline-ink"
      >
        <span
          data-tile-cell=""
          className={cn(
            CELL,
            "relative flex flex-col border bg-paper-2",
            selected ? "border-ink" : "border-hair",
            raised ? "raise" : COVER_AT_REST,
          )}
        >
          {item.kind === "piece" && item.thumbnail ? (
            <ThumbnailCard
              src={thumbnailSrc(item.thumbnail)}
              title={item.title}
              meta={cardMeta || item.subtitle}
              isVideo={item.isVideo}
              icon={icon}
              versionTag={versionTag}
            />
          ) : item.kind === "piece" && item.piece.kind === "picture" && face ? (
            <LibraryPictureCard
              file={face}
              title={item.title}
              meta={cardMeta || item.subtitle}
              versionTag={versionTag}
            />
          ) : (
            <LibraryPaperCard
              icon={icon}
              category={category}
              title={item.title}
              meta={cardMeta || item.subtitle}
              versionTag={versionTag}
              isExternal={item.kind === "link"}
              isVideo={item.kind === "piece" && item.isVideo}
            />
          )}
        </span>
      </button>

      {downloadable && onToggleSelect && (
        <span
          className={cn(
            "absolute top-2 left-2 z-10 transition-opacity duration-150",
            selected || anySelected
              ? "opacity-100"
              : "opacity-0 group-focus-within/tile:opacity-100 group-hover/tile:opacity-100",
          )}
        >
          <Button
            type="button"
            variant={selected ? "primary" : "quiet"}
            size="icon-xs"
            aria-label={selected ? "Deselect item" : "Select item"}
            aria-pressed={selected}
            title={selected ? "Deselect item" : "Select item"}
            onClick={(event) => {
              event.stopPropagation();
              onToggleSelect();
            }}
          >
            <Icon name="check" size="xs" />
          </Button>
        </span>
      )}

      <span className="absolute right-2.5 bottom-2 z-10 flex items-center gap-1">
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
      </span>

      {raised && <LibraryPreviewPopover item={item} age={age} />}
    </li>
  );
}

function LibraryPaperCard({
  icon,
  category,
  title,
  meta,
  versionTag,
  isExternal,
  isVideo,
}: {
  icon: IconName;
  category: string;
  title: string;
  meta: string;
  versionTag: string | null;
  isExternal: boolean;
  isVideo: boolean;
}) {
  return (
    <span data-cover="" data-tile-visual="" className="flex size-full flex-col bg-paper-2">
      <span
        data-cover-band=""
        className="flex flex-none items-center justify-between gap-2 border-b border-hair bg-paper px-3.5 py-2.5"
      >
        <span className="inline-flex min-w-0 items-center gap-1.5 text-faint font-medium text-ink-2">
          <Icon name={icon} size="xs" className="size-3.5 flex-none text-ink-2" />
          <span className="truncate">{category}</span>
        </span>
        {versionTag ? (
          <span className="flex-none rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink-3 shadow-(--shadow-line) tabular-nums">
            {versionTag}
          </span>
        ) : isExternal ? (
          <Icon name="out" size="xs" className="flex-none text-ink-3" />
        ) : isVideo ? (
          <span className="flex size-5 flex-none items-center justify-center rounded-full bg-paper-2 text-ink-2 shadow-(--shadow-line)">
            <Icon name="play" size="xs" className="size-3" />
          </span>
        ) : null}
      </span>
      <span className="flex min-h-0 flex-1 flex-col justify-between gap-2 px-3.5 py-3">
        <span className="line-clamp-2 text-row font-medium text-ink [overflow-wrap:anywhere]">
          {title}
        </span>
        <span className="truncate text-faint text-ink-3 group-focus-within/tile:pr-8 group-hover/tile:pr-8">
          {meta}
        </span>
      </span>
    </span>
  );
}

function ThumbnailCard({
  src,
  title,
  meta,
  isVideo,
  icon,
  versionTag,
}: {
  src: string;
  title: string;
  meta: string;
  isVideo: boolean;
  icon: IconName;
  versionTag: string | null;
}) {
  return (
    <span className="flex size-full flex-col bg-paper-2">
      <span className="relative min-h-0 flex-1 overflow-hidden bg-paper-3">
        <img alt="" data-tile-visual="" src={src} className="size-full object-cover" />
        {isVideo && (
          <span
            aria-hidden="true"
            className="absolute right-2.5 bottom-2.5 flex size-7 items-center justify-center rounded-full bg-paper-2 text-ink shadow-(--shadow-line)"
          >
            <Icon name={icon} size="xs" />
          </span>
        )}
        {versionTag && (
          <span className="absolute top-2 right-2 rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-line) tabular-nums">
            {versionTag}
          </span>
        )}
      </span>
      <span className="flex flex-none flex-col gap-0.5 border-t border-hair bg-paper-2 px-3.5 py-2.5">
        <span className="truncate text-body font-medium text-ink">{title}</span>
        <span className="truncate text-faint text-ink-3 group-focus-within/tile:pr-8 group-hover/tile:pr-8">
          {meta}
        </span>
      </span>
    </span>
  );
}

function LibraryPictureCard({
  file,
  title,
  meta,
  versionTag,
}: {
  file: ArtifactView;
  title: string;
  meta: string;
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
  if (failed) {
    return (
      <LibraryPaperCard
        icon="camera"
        category={PIECE_KIND_WORD.picture}
        title={title}
        meta={meta}
        versionTag={versionTag}
        isExternal={false}
        isVideo={false}
      />
    );
  }
  return (
    <span className="flex size-full flex-col bg-paper-2">
      <span
        ref={box}
        data-tile-visual=""
        className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-paper-3"
      >
        {bytes && <img ref={attach} alt="" loading="lazy" className="size-full object-contain" />}
        {versionTag && (
          <span className="absolute top-2 right-2 rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-line) tabular-nums">
            {versionTag}
          </span>
        )}
      </span>
      <span className="flex flex-none flex-col gap-0.5 border-t border-hair bg-paper-2 px-3.5 py-2.5">
        <span className="truncate text-body font-medium text-ink">{title}</span>
        <span className="truncate text-faint text-ink-3 group-focus-within/tile:pr-8 group-hover/tile:pr-8">
          {meta}
        </span>
      </span>
    </span>
  );
}

function LibraryPreviewPopover({ item, age }: { item: LibraryItem; age: string | null }) {
  const meta = metadataOf(item);
  const source = sourceInfoOf(item);
  const hasThumbnail = item.kind === "piece" && item.thumbnail !== null;
  const isVideo = item.kind === "piece" && item.isVideo;

  return (
    <div
      data-library-preview=""
      role="tooltip"
      className="pointer-events-none absolute top-full right-0 left-0 z-30 mt-2 flex flex-col gap-2 overflow-hidden rounded-[10px] border border-hair bg-paper-2 p-3 shadow-(--shadow-pop)"
    >
      {hasThumbnail && item.kind === "piece" && item.thumbnail ? (
        <div className="relative h-24 w-full overflow-hidden rounded-[6px] border border-hair bg-paper-3">
          <img alt="" src={thumbnailSrc(item.thumbnail)} className="size-full object-cover" />
          {isVideo && (
            <span className="absolute bottom-1.5 left-1.5 inline-flex items-center gap-1 rounded-full bg-paper-2 px-2 py-0.5 text-label font-medium text-ink shadow-(--shadow-line)">
              <Icon name="play" size="xs" />
              Video preview
            </span>
          )}
        </div>
      ) : isVideo ? (
        <div className="flex h-20 w-full items-center justify-center gap-2 rounded-[6px] border border-hair bg-paper text-faint font-medium text-ink-2">
          <Icon name="play" size="s" />
          <span>Video preview</span>
        </div>
      ) : null}

      <div className="flex flex-col gap-1">
        <p className="m-0 text-body font-medium text-ink [overflow-wrap:anywhere]">{item.title}</p>
        <p className="m-0 text-faint text-ink-2">{meta}</p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hair pt-2 text-faint text-ink-3">
        <span className="min-w-0 truncate">{age ? `${source} · ${age}` : source}</span>
        <span className="flex-none rounded-full border border-hair bg-paper px-2 py-0.5 text-label font-medium text-ink-2">
          {item.visibility}
        </span>
      </div>
    </div>
  );
}
