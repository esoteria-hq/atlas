// One piece in Make's gallery: a button in a 4:3 cell showing the picture whole, or a cover.
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { AGAIN_IF_UNANSWERED, unanswered } from "../../api/read-again";
import { useSources } from "../../api/sources";
import { Icon, type IconName } from "../../components/icon";
import { ROVING_ROW } from "../../components/use-roving-list";
import { agoOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { sizeOf } from "../files/file-words";
import { parseDelimited } from "../files/TextViews";
import { KIND_MARK } from "./kinds";
import { versionsWords } from "./make-words";
import { type Piece, titleOf } from "./pieces";

/** Make's grid of tiles, which the area boards share. */
export const GRID = "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 p-0";
export const CELL = "aspect-[4/3] w-full overflow-hidden rounded-[10px]";
export const AT_REST = "shadow-(--shadow-line)";
export const COVER_AT_REST = "shadow-(--shadow-card)";

export const COVER_INSET =
  "relative mt-2.5 flex min-h-[72px] flex-1 flex-col overflow-hidden rounded-md bg-paper shadow-(--shadow-line)";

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
}: {
  piece: Piece;
  now: number;
  showSize: boolean;
  onOpen: (piece: Piece) => void;
  arrived?: boolean;
}) {
  const face = piece.versions[0];
  const [pointer, setPointer] = useState(false);
  const [focused, setFocused] = useState(false);
  if (!face) return null;
  const raised = pointer || focused;
  const title = titleOf(face.name);
  const age = agoOf(face.created_at * 1000, new Date(now));
  const caption = [
    versionsWords(piece.versions.length),
    showSize && face.size ? sizeOf(face.size) : null,
  ].filter(Boolean);
  return (
    <li
      data-arrived={arrived || undefined}
      className={cn(
        "flex min-w-0 flex-col gap-1 [contain-intrinsic-size:auto_220px] [content-visibility:auto] [overflow-clip-margin:8px]",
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
          className={cn(
            CELL,
            "group/cell relative block",
            raised
              ? "raise"
              : piece.kind === "picture"
                ? // A picture whose bytes failed is drawn as its cover, so it wears a cover's edge.
                  cn(AT_REST, "has-[[data-cover]]:shadow-(--shadow-card)")
                : COVER_AT_REST,
          )}
          data-tile-cell=""
        >
          {piece.kind === "picture" ? (
            <PictureFace file={face} title={title} />
          ) : thumbnailOf(face) ? (
            <img
              alt=""
              data-tile-visual=""
              src={`data:image/png;base64,${thumbnailOf(face)}`}
              className="size-full bg-paper-3 object-contain"
            />
          ) : (
            <Cover kind={piece.kind} title={title} file={face} />
          )}
          {piece.kind === "picture" && !raised && <PictureRing />}
        </span>
      </button>
      <p
        aria-hidden="true"
        data-tile-caption=""
        className="m-0 flex h-5 min-w-0 items-baseline gap-1.5 text-faint whitespace-nowrap"
      >
        {raised && (
          <>
            <span className="min-w-0 truncate text-ink">{title}</span>
            <span className="flex-none text-ink-3">{[age, ...caption].join(" · ")}</span>
          </>
        )}
      </p>
    </li>
  );
}

const PREVIEW_UNREAD = "Preview didn't load";

const WORDED: ReadonlySet<Piece["kind"]> = new Set(["deck", "document", "sheet"]);
const COVER_LINES = 8;

export function coverLines(text: string, kind: Piece["kind"]): string[] {
  let body = text;
  if (kind === "deck") {
    const slides = text.split(/^<!-- Slide number: \d+ -->$/m).filter((part) => part.trim());
    body = (slides[0] ?? "").split(/^### Notes:$/m)[0] ?? "";
  }
  if (kind === "sheet") body = sheetRows(text);
  return body
    .split("\n")
    .filter(
      (line) => !/^\s*!\[[^\]]*\]\([^)]*\)\s*$/.test(line) && !/^<!--.*-->$/.test(line.trim()),
    )
    .map((line) =>
      line
        .replace(/[\p{Cc}\p{Cf}]/gu, "")
        .replace(/^\s{0,3}(#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s?)/, "")
        .replace(/[*_`]/g, "")
        .replace(/\s+/g, " ")
        .trim(),
    )
    .filter((line) => line !== "" && !/^[-|:\s]+$/.test(line))
    .slice(0, COVER_LINES);
}

function sheetRows(text: string): string {
  return text
    .split("\n")
    .filter((line) => !/^Sheet: /.test(line))
    .map((line) =>
      (parseDelimited(line, ",")[0] ?? [])
        .map((cell) => cell.trim())
        .filter((cell) => cell !== "")
        .join(", "),
    )
    .filter((row) => row !== "")
    .join("\n");
}

function Cover({ kind, title, file }: { kind: Piece["kind"]; title: string; file: ArtifactView }) {
  const sources = useSources();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const read = useQuery({
    queryKey: ["cover-words", file.id],
    enabled: near && WORDED.has(kind),
    queryFn: async () => coverLines((await sources.fileText(file.id)).text, kind),
    staleTime: Infinity,
    ...AGAIN_IF_UNANSWERED,
  });
  const lines = read.data ?? [];
  const waiting = WORDED.has(kind) && read.isPending;
  return (
    <span ref={box} data-cover="" className="flex size-full flex-col bg-paper-2 px-4 pt-4 pb-4">
      <span className="line-clamp-2 flex-none text-title font-medium text-ink [overflow-wrap:anywhere]">
        {title}
      </span>
      {lines.length > 0 ? (
        <span
          data-tile-visual=""
          data-cover-words=""
          className={cn(COVER_INSET, "gap-0.5 px-2.5 pt-2 text-label leading-[1.35] text-ink-2")}
        >
          {lines.map((line, i) => (
            <span key={i} className={i === 0 ? "font-medium text-ink" : undefined}>
              {line}
            </span>
          ))}
          <span className="absolute right-2 bottom-2 inline-flex rounded-[4px] bg-paper text-ink-3">
            <Icon name={KIND_MARK[kind]} size="xs" className="size-3.5" />
          </span>
        </span>
      ) : waiting ? (
        <span data-tile-waiting="" className={COVER_INSET} />
      ) : read.isError && unanswered(read.error) ? (
        <span
          data-cover-unread=""
          className={cn(COVER_INSET, "items-center justify-center px-2.5 text-label text-ink-3")}
        >
          {PREVIEW_UNREAD}
        </span>
      ) : (
        <span data-cover-inset="" className={cn(COVER_INSET, "items-center justify-center")}>
          <CoverGlyph kind={kind} />
        </span>
      )}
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

function PictureRing() {
  return (
    <span
      aria-hidden="true"
      data-picture-ring=""
      className="pointer-events-none absolute inset-0 rounded-[10px] shadow-[inset_0_0_0_1px_var(--color-hair-2)] group-has-[[data-cover]]/cell:hidden"
    />
  );
}

function PictureFace({ file, title }: { file: ArtifactView; title: string }) {
  const sources = useSources();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const { attach, bytes, failed } = usePicture(
    near
      ? viewedPicture(sources, { id: file.id, name: file.name, mediaType: file.media_type })
      : null,
  );
  if (failed) return <Cover kind="picture" title={title} file={file} />;
  return (
    <span
      ref={box}
      data-tile-visual=""
      data-tile-waiting={bytes ? undefined : ""}
      className="flex size-full items-center justify-center bg-paper-3"
    >
      {bytes && (
        <img
          ref={attach}
          alt=""
          loading="lazy"
          data-piece-picture=""
          className="size-full object-contain"
        />
      )}
    </span>
  );
}

export function TileCell({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn(CELL, "relative block", className)}>{children}</span>;
}
