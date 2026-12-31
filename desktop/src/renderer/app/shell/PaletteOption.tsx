// One of ⌘K's results: icon, title, subtitle or snippet, metadata, and row actions.
import { Fragment, type PointerEvent, type ReactNode } from "react";
import type { SnippetPart } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Keycap } from "../../components/ui/keycap";
import { cn } from "../../lib/utils";

const RAISED = "bg-ink/[0.045]";

/** Whether the hand moved: a list drawn or scrolled under a resting pointer is no choice. */
export const moves = (event: PointerEvent): boolean =>
  event.movementX !== 0 || event.movementY !== 0;

/** A file an answer names on a line of its own, which the chat draws as a card. */
const FILE_LINES = /\s*\bMEDIA:\S+(?: \S+\.\w+)*/g;

export function PaletteOption({
  id,
  selected,
  lead,
  tone,
  group,
  sub,
  meta,
  snippet,
  end,
  onPick,
  onHover,
  onActions,
  children,
}: {
  id: string;
  selected: boolean;
  lead?: ReactNode;
  tone?: "needs" | undefined;
  group?: string;
  sub?: string | undefined;
  meta?: string | undefined;
  snippet?: SnippetPart[] | undefined;
  end?: string;
  onPick: () => void;
  onHover?: () => void;
  onActions?: () => void;
  children: ReactNode;
}) {
  return (
    <div
      role="option"
      id={id}
      data-group={group}
      aria-selected={selected}
      onClick={onPick}
      onPointerMove={(event) => moves(event) && onHover?.()}
      className={cn(
        "group/opt flex min-h-12 flex-none cursor-pointer items-center justify-between gap-3 rounded-[14px] px-2.5 py-1.5 text-left text-body text-ink transition-colors",
        "[@media(hover:hover)]:hover:bg-ink/[0.045]",
        selected && RAISED,
      )}
    >
      {lead}
      <span className="flex min-w-0 flex-1 flex-col">
        <span data-label className="truncate font-medium">
          {children}
        </span>
        {sub && !snippet && <span className="truncate text-faint text-ink-3">{sub}</span>}
        {snippet && (
          <span className="line-clamp-2 text-faint text-ink-3">
            {snippet.map((part, i) =>
              part.match ? (
                <mark key={i} className="rounded-[4px] bg-well px-0.5 font-medium text-ink">
                  {part.text}
                </mark>
              ) : (
                <Fragment key={i}>{part.text.replace(FILE_LINES, "")}</Fragment>
              ),
            )}
          </span>
        )}
      </span>
      <span className="flex flex-none items-center gap-1.5">
        {end ? (
          <span className="flex-none text-faint text-ink-3">{end}</span>
        ) : (
          <>
            {!selected && meta && (
              <span
                className={cn(
                  "flex-none text-faint",
                  tone === "needs"
                    ? "rounded-[6px] bg-paper-3 px-2 py-0.5 font-medium text-ink"
                    : "text-ink-3",
                )}
              >
                {meta}
              </span>
            )}
            {onActions && (
              <button
                type="button"
                data-raw="chip"
                tabIndex={-1}
                aria-label="More actions"
                onMouseDown={(event) => event.preventDefault()}
                onClick={(event) => {
                  event.stopPropagation();
                  onActions();
                }}
                className={cn(
                  "grid size-6 flex-none place-items-center rounded-[6px] text-ink-3 transition-opacity hover:bg-paper-3 hover:text-ink",
                  selected
                    ? "opacity-100"
                    : "pointer-events-none opacity-0 group-hover/opt:pointer-events-auto group-hover/opt:opacity-100",
                )}
              >
                <Icon name="more" size="xs" />
              </button>
            )}
            {selected && (
              <Keycap className="flex-none" aria-hidden="true">
                ↵
              </Keycap>
            )}
          </>
        )}
      </span>
    </div>
  );
}
