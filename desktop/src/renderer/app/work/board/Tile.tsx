// One board tile: one `button` that reads as a door, filling its place on the lane, with the ink of
// what it is across its corner.
import type { ReactNode } from "react";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { useTileLit } from "../../../lib/keyboard-focus";
import type { Light } from "../../../lib/lights";
import { cn } from "../../../lib/utils";
import { CoverGlyph, type CoverKind } from "../../make";

/** What a thing holds, under its name: a hairline, then its own words or rows, cut by the tile. */
export const PEEK_INSET =
  "mt-3 flex min-h-0 flex-1 flex-col overflow-hidden border-t border-hair-2 pt-3";

export function BoardTile({
  tile,
  id,
  label,
  description,
  onOpen,
  light,
  arrived = false,
  disabled = false,
  children,
}: {
  tile: string;
  id: string;
  label: string;
  description?: string | undefined;
  onOpen?: () => void;
  /** The ink of what it is, across its corner; none for a figure, whose colour is its book's. */
  light?: Light | undefined;
  arrived?: boolean;
  disabled?: boolean;
  children: ReactNode;
}) {
  const { lit: raised, on } = useTileLit();
  return (
    <li
      data-board-tile={tile}
      data-walk-item={light ?? ""}
      data-walk-name={label}
      data-arrived={arrived || undefined}
      className={cn(
        "relative flex min-h-0 min-w-0",
        arrived && "animate-open motion-reduce:animate-none",
      )}
      onPointerEnter={on.onPointerEnter}
      onPointerLeave={on.onPointerLeave}
    >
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
        onFocus={on.onFocus}
        onBlur={on.onBlur}
        data-lit={raised || undefined}
        className={cn(
          "leaf relative flex min-w-0 flex-1 overflow-hidden rounded-paper-2 text-left outline-offset-2",
          !onOpen && "cursor-default",
        )}
      >
        <span data-tile-cell="" className="relative flex min-w-0 flex-1">
          {children}
        </span>
      </button>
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
    <span className="flex size-full flex-col p-4">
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
        className={cn(PEEK_INSET, "gap-2 text-meta text-ink-2")}
      >
        {children}
      </span>
    </span>
  );
}

export function WaitingFace({ title }: { title: ReactNode }) {
  return (
    <span className="flex size-full flex-col p-4">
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
    <span data-cover="" className="flex size-full flex-col p-4">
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
