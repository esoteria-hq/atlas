// One of ⌘K's results: its icon, its words and its group (old Atlas `.capsule .opt`).
import { Fragment, type ReactNode } from "react";
import type { SnippetPart } from "../../../contract/generated";
import { Icon, type IconName } from "../../components/icon";
import { cn } from "../../lib/utils";

const ONE: Record<string, string> = {
  Sessions: "Chat",
  People: "Person",
  Deals: "Deal",
  Topics: "Topic",
  Meetings: "Meeting",
};

const RAISED = "bg-paper shadow-(--shadow-line)";

export function PaletteOption({
  id,
  selected,
  icon,
  group,
  sub,
  snippet,
  onPick,
  children,
}: {
  id: string;
  selected: boolean;
  icon: IconName;
  group: string;
  sub?: string;
  snippet?: SnippetPart[];
  onPick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="option"
      id={id}
      aria-selected={selected}
      onClick={onPick}
      className={cn(
        "flex min-h-11 flex-none items-center gap-3 rounded-inset px-2.5 py-1.5 text-left text-body",
        "[@media(hover:hover)]:hover:bg-paper",
        selected && RAISED,
      )}
    >
      <Icon name={icon} size="s" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span data-label className="truncate">
          {children}
          {sub && <span className="text-faint text-ink-3"> {sub}</span>}
        </span>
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
      {group !== "Go to" && <span className="text-faint text-ink-3">{ONE[group] ?? group}</span>}
    </button>
  );
}
