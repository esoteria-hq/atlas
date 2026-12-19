// One of ⌘K's results: icon, title, subtitle or snippet, metadata, and row actions.
import { Fragment, type ReactNode } from "react";
import type { SnippetPart } from "../../../contract/generated";
import { Icon, type IconName } from "../../components/icon";
import { Keycap } from "../../components/ui/keycap";
import { cn } from "../../lib/utils";

const RAISED = "bg-paper shadow-(--shadow-line)";

export function PaletteOption({
  id,
  selected,
  icon,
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
  icon?: IconName;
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
      onMouseEnter={onHover}
      className={cn(
        "group/opt flex min-h-[42px] flex-none cursor-pointer items-center justify-between gap-2.5 rounded-inset px-2.5 py-1.5 text-left text-body text-ink transition-colors",
        "[@media(hover:hover)]:hover:bg-paper",
        selected && RAISED,
      )}
    >
      {icon && (
        <span
          aria-hidden="true"
          className={cn(
            "grid size-7 flex-none place-items-center rounded-[6px] transition-colors",
            tone === "needs" ? "bg-save-soft text-save" : selected ? "text-ink" : "text-ink-2",
          )}
        >
          <Icon name={icon} size="s" />
        </span>
      )}
      <span className="flex min-w-0 flex-1 flex-col">
        <span data-label className="truncate">
          {children}
        </span>
        {sub && !snippet && <span className="truncate text-faint text-ink-3">{sub}</span>}
        {snippet && (
          <span className="line-clamp-2 text-faint text-ink-3">
            {snippet.map((part, i) =>
              part.match ? (
                <mark key={i} className="rounded-[4px] bg-grow-soft px-0.5 font-medium text-ink">
                  {part.text}
                </mark>
              ) : (
                <Fragment key={i}>{part.text}</Fragment>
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
                  "flex-none text-faint figure",
                  tone === "needs"
                    ? "rounded-full bg-save-soft px-2 py-0.5 font-medium text-save"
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
