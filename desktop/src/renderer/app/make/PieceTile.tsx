// One piece in Make's gallery (FIX-SPEC-R6 S12, R165): a button in a 4:3 cell, so rows end level
// and the arrows walk a true grid. A picture is shown whole on the chalk tint, never cropped; any
// other piece is a cover until the engine sends a thumbnail (needs Vivek, V31): its title at 17 px
// and, never a title alone (FIX-SPEC-VISUAL V-R7), its own first lines in a paper inset (a deck's
// first slide, a document's or sheet's first lines, read from `artifact.text` once near view) with
// the kind's small mark at its foot. A file whose words cannot be read keeps the same inset, with
// its kind's glyph centred in it (DESIGN-ROUND-START-TILES 2.4), so it has its neighbours'
// silhouette. A worded cover shows its title over that inset, empty and still, until its words are
// read, then the words, or the glyph when there are none (M-21, M-22). Under it, 20 px of reserved room: empty at
// rest, the name and age (and a count of versions) on the raised tile.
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

/** The one 4:3 cell every tile sits in. */
export const CELL = "aspect-[4/3] w-full overflow-hidden rounded-[10px]";
/** At rest a picture is only its hairline (no card around it); raised, it wears the raise. The
 * hairline is drawn inside the cell too (`PictureRing`, FIX-SPEC-VISUAL V-R24), so a white picture
 * still has an edge on all four sides on the white page. */
export const AT_REST = "shadow-(--shadow-line)";
/** A cover is paper on the page's paper: at rest it wears the card's own line, which reads as a
 * tile's edge where the hairline did not (REVIEW-FINAL); the li's clip margin lets it draw on all
 * four sides. */
export const COVER_AT_REST = "shadow-(--shadow-card)";

/** The box a cover's three answers share, and its waiting room (FIX-SPEC-VISUAL M-22a): its words,
 * its kind's glyph centred, or, until its read answers, nothing at all. From the first paint the
 * tile has its neighbours' silhouette; the only thing that ever arrives is ink. */
export const COVER_INSET =
  "relative mt-2.5 flex min-h-[72px] flex-1 flex-col overflow-hidden rounded-md bg-paper shadow-(--shadow-line)";

/** A file as a newer engine may send it, with a thumbnail (engine ask 5b; needs Vivek, V31). */
type MaybeThumbnail = ArtifactView & { thumbnail?: unknown };
const thumbnailOf = (file: MaybeThumbnail): string | null =>
  typeof file.thumbnail === "string" && file.thumbnail ? file.thumbnail : null;

/** Whether `ref`'s element is within one screen of view (always, with no observer to ask). */
function useNearView(ref: { current: Element | null }): boolean {
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver(([entry]) => entry?.isIntersecting && setNear(true), {
      // The page scrolls inside the shell's main, not the window (A-NEAR).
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
  /** Manage is on: the raised caption names the size. */
  showSize: boolean;
  onOpen: (piece: Piece) => void;
  /** It was being made a moment ago: it opens into its place (R5's one open, 200 ms). */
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
      // A tile out of view is skipped; the clip margin lets the cell's edge, its raise and the
      // keyboard's outline draw past the li's box, as RailSessions.tsx's rows do (7.5, ruling 1).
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
      {/* Reserved room: the tile's height never changes as it is raised. */}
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

/** What a cover says when Atlas never answered its read. */
const PREVIEW_UNREAD = "Preview didn't load";

/** The kinds whose cover reads the file's own words (V-R7). */
const WORDED: ReadonlySet<Piece["kind"]> = new Set(["deck", "document", "sheet"]);
/** The most lines a cover's inset holds. */
const COVER_LINES = 8;

/** A file's first lines as its cover shows them: for a deck, its first slide's words; for a sheet,
 * its cells, a row a line; for any other file, its first lines; markdown's marks, picture lines,
 * control characters and blank lines left out. A file whose text says nothing gets no lines, so
 * its cover wears its kind's glyph. */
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
        // Control and format characters say nothing: an Office file read as text is mostly these
        // (N-6: a cover that drew an empty inset).
        .replace(/[\p{Cc}\p{Cf}]/gu, "")
        .replace(/^\s{0,3}(#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s?)/, "")
        .replace(/[*_`]/g, "")
        .replace(/\s+/g, " ")
        .trim(),
    )
    .filter((line) => line !== "" && !/^[-|:\s]+$/.test(line))
    .slice(0, COVER_LINES);
}

/** A sheet's text as the engine reads it (`sheets_as_csv`): each sheet's rows as CSV under a
 * `Sheet: <title>` line, which is the reader's label, not the user's, so it is dropped (M-17). Each
 * row becomes its non-empty cells joined by a comma and a space. */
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
  // A read that is never made is pending too, so only a worded kind waits (M-21).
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
          {/* The kind's 14 px mark at the inset's foot, on its own paper. */}
          <span className="absolute right-2 bottom-2 inline-flex rounded-[4px] bg-paper text-ink-3">
            <Icon name={KIND_MARK[kind]} size="xs" className="size-3.5" />
          </span>
        </span>
      ) : waiting ? (
        // Still and empty: no breath, no mark at its foot (M-22).
        <span data-tile-waiting="" className={COVER_INSET} />
      ) : read.isError && unanswered(read.error) ? (
        // Atlas never answered: the words aren't missing, so not the kind's glyph, which says the
        // file has none. It reads again as `AGAIN_IF_UNANSWERED` says.
        <span
          data-cover-unread=""
          className={cn(COVER_INSET, "items-center justify-center px-2.5 text-label text-ink-3")}
        >
          {PREVIEW_UNREAD}
        </span>
      ) : (
        // Nothing to show: Make's own words box, the kind's glyph centred in it (2.4).
        <span data-cover-inset="" className={cn(COVER_INSET, "items-center justify-center")}>
          <CoverGlyph kind={kind} />
        </span>
      )}
    </span>
  );
}

/** What a cover can stand for: a piece's kind, or a list with no rows yet. */
export type CoverKind = Piece["kind"] | "list";

/** Each cover's mark (FIX-SPEC-VISUAL V-R27, V-R28): the kind's own glyph from the app's icon set,
 * Make's `KIND_MARK`; a list with no rows yet, `people`. */
const COVER_GLYPH: Readonly<Record<CoverKind, IconName>> = { ...KIND_MARK, list: "people" };

/** A cover's kind as its glyph at 22 px, the set's `l`, in the third ink, on the inset's chalk
 * (DESIGN-ROUND-START-TILES 2.4): a cover whose words cannot be read, a picture whose bytes cannot,
 * a list with no rows yet. Always under its title. A mark has a size, not a share (V-R26); the svg
 * is the mark the verifier sizes. */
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

/** The line token's own hairline, inside a picture's cell on all four sides, over the picture
 * (V-R24): at rest only; raised, the cell wears the raise; a picture drawn as its cover wears the
 * cover's edge instead. */
function PictureRing() {
  return (
    <span
      aria-hidden="true"
      data-picture-ring=""
      className="pointer-events-none absolute inset-0 rounded-[10px] shadow-[inset_0_0_0_1px_var(--color-hair-2)] group-has-[[data-cover]]/cell:hidden"
    />
  );
}

/** A picture, whole in its cell; its bytes are read only once it is near view, and its local URL
 * is let go when it leaves. */
function PictureFace({ file, title }: { file: ArtifactView; title: string }) {
  const sources = useSources();
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const { attach, bytes, failed } = usePicture(
    near
      ? viewedPicture(sources, { id: file.id, name: file.name, mediaType: file.media_type })
      : null,
  );
  // Its bytes could not be read: its cover, never an empty cell (E-3, the live run's F3).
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

/** A cell-shaped place in the grid for something that is not a piece yet (the making tile). */
export function TileCell({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn(CELL, "relative block", className)}>{children}</span>;
}
