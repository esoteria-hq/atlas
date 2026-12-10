// One of ⌘K's results: pure typography with optional subtitle or search snippet.
import { Fragment, type ReactNode } from "react";
import type { SnippetPart } from "../../../contract/generated";
import { Keycap } from "../../components/ui/keycap";
import { cn } from "../../lib/utils";

const RAISED = "bg-paper shadow-(--shadow-line)";

export function PaletteOption({
  id,
  selected,
  group,
  sub,
  snippet,
  end,
  onPick,
  children,
}: {
  id: string;
  selected: boolean;
  group?: string;
  sub?: string | undefined;
  snippet?: SnippetPart[] | undefined;
  end?: string;
  onPick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="option"
      id={id}
      data-group={group}
      aria-selected={selected}
      onClick={onPick}
      className={cn(
        "flex min-h-10 flex-none items-center justify-between gap-3 rounded-inset px-3 py-1.5 text-left text-body text-ink",
        "[@media(hover:hover)]:hover:bg-paper",
        selected && RAISED,
      )}
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span data-label className="truncate">
          {children}
        </span>
        {sub && !snippet && <span className="truncate text-faint text-ink-3">{sub}</span>}
        {snippet && (
          <span className="line-clamp-2 text-faint text-ink-3">
            {snippet.map((part, i) =>
              part.match ? (
                <mark key={i} className="bg-transparent font-bold text-ink">
                  {part.text}
                </mark>
              ) : (
                <Fragment key={i}>{part.text}</Fragment>
              ),
            )}
          </span>
        )}
      </span>
      {end ? (
        <span className="flex-none text-faint text-ink-3">{end}</span>
      ) : selected ? (
        <Keycap className="flex-none" aria-hidden="true">
          ↵
        </Keycap>
      ) : null}
    </button>
  );
}
