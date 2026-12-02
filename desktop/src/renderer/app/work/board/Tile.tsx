// One board tile (FIX-SPEC-AREAS 4.2, A-R5, A-R6, E-1): one `button`, paper-2 with
// the cover's edge at rest and Make's raise on hover and focus, so it reads as a door. Under it,
// Make's 20 px of reserved room: empty at rest, the tile's caption once raised, so its height never
// changes. A tile carries no keys and never takes the light; raising it moves nothing else.
// Two anatomies: the peek tile (A, in Make's 4:3 cell: title, a 20 px meta row, then a peek of the
// thing itself rising from the tile's foot) and the face tile (B, a fixed 128 px: a mark or face, a
// name, one line, a foot row; Fable's early look E-1, so a few short lines never float in a big box).
// No tile wears a light: a working tile's sign is the working orb (A-R17 as amended).
import type { ReactNode } from "react";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { useTileLit } from "../../../lib/keyboard-focus";
import { cn } from "../../../lib/utils";
import { CELL, COVER_AT_REST, CoverGlyph, type CoverKind } from "../../make";

/** A face tile's cell: Make's width and corners at a fixed 128 px (E-1). */
export const FACE_CELL = "h-32 w-full overflow-hidden rounded-[10px]";

/** The peek's inset, which a peek tile's three answers share and its waiting room is (FIX-SPEC-VISUAL
 * M-22b): the thing's own content, its kind's glyph centred, or, until its read answers, nothing. */
export const PEEK_INSET =
  "mt-3 -mb-2 flex min-h-[72px] flex-1 flex-col overflow-hidden rounded-t-md bg-paper shadow-(--shadow-line)";

/** Make's grid: 200 px columns that fill the page (3 at 840, 4 at 1280, 5 at 1440). */
export const BOARD_GRID =
  "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 p-0";

export function BoardTile({
  tile,
  id,
  label,
  description,
  caption,
  onOpen,
  face = false,
  extra,
  arrived = false,
  disabled = false,
  children,
}: {
  /** The kind of tile, for tests and the captures: `campaign`, `list`, `read`. */
  tile: string;
  id: string;
  /** Its name for a screen reader: what it is, then its state. */
  label: string;
  description?: string;
  /** The raised tile's words under it; none keeps the room empty. */
  caption?: ReactNode;
  /** Its press; none for a tile that opens nothing (a balance). */
  onOpen?: () => void;
  /** A face tile (anatomy B): 128 px tall, not 4:3 (E-1). */
  face?: boolean;
  /** The one key a tile may carry (A-R57: Join on the next meeting), beside the tile's own button
   * at its foot, never inside it. */
  extra?: ReactNode;
  /** It came a moment ago: it opens into its place (R5's one open, 200 ms). */
  arrived?: boolean;
  /** Its press waits (out of reach). */
  disabled?: boolean;
  children: ReactNode;
}) {
  // One tile lit in the window (8.3 H14): keyboard-led, the one holding focus; else the one under
  // the pointer.
  const { lit: raised, on } = useTileLit();
  return (
    <li
      data-board-tile={tile}
      data-arrived={arrived || undefined}
      className={cn(
        "flex min-w-0 flex-col gap-1",
        arrived && "animate-open motion-reduce:animate-none",
      )}
    >
      <div className="relative">
        <button
          type="button"
          {...ROVING_ROW}
          data-tile-id={id}
          aria-label={label}
          aria-description={description}
          aria-disabled={disabled || undefined}
          onClick={() => {
            if (!disabled) onOpen?.();
          }}
          {...on}
          className="block w-full rounded-[10px] text-left outline-offset-2"
        >
          <span
            data-tile-cell=""
            className={cn(
              face ? FACE_CELL : CELL,
              "relative block bg-paper-2",
              raised ? "raise" : COVER_AT_REST,
            )}
          >
            {children}
          </span>
        </button>
        {extra && <span className="absolute right-3 bottom-3">{extra}</span>}
      </div>
      {/* Reserved room: the tile's height never changes as it is raised. */}
      <p
        aria-hidden="true"
        data-tile-caption=""
        className="m-0 flex h-5 min-w-0 items-baseline text-faint whitespace-nowrap text-ink-3"
      >
        {raised && caption ? <span className="min-w-0 truncate">{caption}</span> : null}
      </p>
    </li>
  );
}

/** Anatomy A: the title (17 px, two lines at most), the meta row (a 14 px mark, then 12 px words),
 * then the peek: the page's paper inset 16 px from each side, its top corners rounded, running off
 * the tile's foot, holding the thing's own content at 11 px. */
export function PeekFace({
  title,
  meta,
  children,
}: {
  title: ReactNode;
  meta: ReactNode;
  children: ReactNode;
}) {
  return (
    <span className="flex size-full flex-col px-4 pt-4">
      <span className="line-clamp-2 flex-none text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]">
        {title}
      </span>
      <span
        data-meta=""
        className="mt-1 flex h-5 min-w-0 flex-none items-center gap-1.5 text-faint whitespace-nowrap text-ink-3"
      >
        {meta}
      </span>
      <span
        data-peek=""
        data-tile-visual=""
        className={cn(PEEK_INSET, "gap-1.5 px-3 pt-2.5 text-label text-ink-2")}
      >
        {children}
      </span>
    </span>
  );
}

/** Anatomy B: a mark or face top left, the name at 17 px, one line under it, and a foot row. */
export function FaceFace({
  mark,
  name,
  line,
  footLeft,
  footRight,
  side = false,
}: {
  mark?: ReactNode;
  name: ReactNode;
  line?: ReactNode;
  footLeft?: ReactNode;
  footRight?: ReactNode;
  /** The mark is a 40 px face or app mark (V-R6): it stands beside the name and its line, so the
   * 128 px tile keeps room for two lines of each and its foot. */
  side?: boolean;
}) {
  // The name and the line each wrap to two lines before they are cut (the end review); the line
  // gives way first, so the foot always shows.
  const words = (
    <>
      <span
        data-face-name=""
        className={cn(
          "line-clamp-2 flex-none text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]",
          mark && !side && "mt-1",
        )}
      >
        {name}
      </span>
      {line && (
        <span
          data-face-line=""
          className="line-clamp-2 min-h-0 overflow-hidden text-meta text-ink-3 [overflow-wrap:anywhere]"
        >
          {line}
        </span>
      )}
    </>
  );
  return (
    <span className="flex size-full flex-col p-4">
      {side && mark ? (
        <span className="flex min-h-0 items-start gap-3">
          <span className="flex flex-none">{mark}</span>
          <span className="flex min-h-0 min-w-0 flex-col">{words}</span>
        </span>
      ) : (
        <>
          {mark && <span className="flex flex-none items-center">{mark}</span>}
          {words}
        </>
      )}
      {(footLeft || footRight) && (
        <span className="mt-auto flex min-w-0 flex-none items-center justify-between gap-2 pt-1 text-faint text-ink-3">
          <span className="flex min-w-0 items-center gap-1.5 truncate">{footLeft}</span>
          {footRight && <span className="flex-none">{footRight}</span>}
        </span>
      )}
    </span>
  );
}

/** A peek tile whose read is not answered yet (M-21, M-22b): its title where both other faces keep
 * it, the meta row's room left empty, and the peek's inset, empty and still, as the room the answer
 * arrives in. Never a mark, a count or an age; the marker is on the room itself. */
export function WaitingFace({ title }: { title: ReactNode }) {
  return (
    <span className="flex size-full flex-col px-4 pt-4">
      <span className="line-clamp-2 flex-none text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]">
        {title}
      </span>
      <span aria-hidden="true" className="mt-1 h-5 flex-none" />
      <span data-tile-waiting="" className={PEEK_INSET} />
    </span>
  );
}

/** A peek tile that has answered with nothing true to peek at (E-3), never a title alone (V-R7):
 * the peek tile's own anatomy (DESIGN-ROUND-START-TILES 2.4): its title, its meta row where a peek
 * tile's is, then the peek's chalk inset with its kind's glyph centred in it, so it keeps its
 * neighbours' silhouette and its glyph sits on chalk. */
export function CoverFace({
  title,
  kind,
  meta,
}: {
  title: ReactNode;
  kind: CoverKind;
  meta?: ReactNode;
}) {
  return (
    <span data-cover="" className="flex size-full flex-col px-4 pt-4">
      <span className="line-clamp-2 flex-none text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]">
        {title}
      </span>
      <span
        data-meta=""
        className="mt-1 flex h-5 min-w-0 flex-none items-center gap-1.5 text-faint whitespace-nowrap text-ink-3"
      >
        {meta}
      </span>
      <span data-cover-inset="" className={cn(PEEK_INSET, "items-center justify-center")}>
        <CoverGlyph kind={kind} />
      </span>
    </span>
  );
}

/** A face: two letters in a ring, as the Rolodex's own list draws one: 40 px leading a tile (V-R28), 28
 * px in a meeting's row of attendees. */
export function Monogram({ letters, small = false }: { letters: string; small?: boolean }) {
  return (
    <span
      aria-hidden="true"
      data-tile-visual=""
      data-face=""
      className={cn(
        "grid flex-none place-items-center rounded-full bg-paper font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
        small ? "size-7 text-label" : "size-10 text-meta",
      )}
    >
      {letters}
    </span>
  );
}
