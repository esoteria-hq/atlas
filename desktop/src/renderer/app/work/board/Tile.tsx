// One board tile: one `button` that reads as a door, with room under it for its raised caption.
import type { ReactNode } from "react";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { useTileLit } from "../../../lib/keyboard-focus";
import { cn } from "../../../lib/utils";
import { CELL, COVER_AT_REST, CoverGlyph, type CoverKind } from "../../make";

export const FACE_CELL = "h-32 w-full overflow-hidden rounded-[10px]";

export const PEEK_INSET =
  "mt-3 -mb-2 flex min-h-[72px] flex-1 flex-col overflow-hidden rounded-t-md bg-paper shadow-(--shadow-line)";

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
  tile: string;
  id: string;
  label: string;
  description?: string;
  caption?: ReactNode;
  onOpen?: () => void;
  face?: boolean;
  extra?: ReactNode;
  arrived?: boolean;
  disabled?: boolean;
  children: ReactNode;
}) {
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
  side?: boolean;
}) {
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
