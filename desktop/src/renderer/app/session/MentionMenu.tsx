// Controlled @ mention listbox popover for Composer, styled to Brand Book v6.6 Light-Paper.
import { Fragment } from "react";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { logoOf } from "../connectors";
import type { MentionItem } from "./mention-query";

const GROUP_LABELS: Record<MentionItem["group"], string> = {
  app: "Apps",
  file: "Files",
  rolodex: "Rolodex",
  doc: "Documents",
};

function MentionMark({ item, active }: { item: MentionItem; active: boolean }) {
  const logo = item.connectorId ? logoOf(item.connectorId) : undefined;
  if (logo) {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="currentColor"
        aria-hidden="true"
        className={cn("size-4 flex-none", active ? "text-ink" : "text-ink-2")}
      >
        <path d={logo.d} />
      </svg>
    );
  }
  return (
    <Icon
      name={item.icon}
      size="s"
      className={cn("flex-none", active ? "text-ink" : "text-ink-3")}
    />
  );
}

export function MentionMenu({
  open,
  items,
  activeIndex,
  onHoverIndex,
  onSelect,
  query,
}: {
  open: boolean;
  items: readonly MentionItem[];
  activeIndex: number;
  onHoverIndex: (index: number) => void;
  onSelect: (item: MentionItem) => void;
  query: string;
}) {
  if (!open) return null;

  const trimmed = query.trim();
  if (items.length === 0) {
    if (!trimmed) return null;
    return (
      <div
        role="listbox"
        aria-label="Mention suggestions"
        className="w-full rounded-[14px] border border-hair bg-paper-2 px-3 py-2.5 text-meta text-ink-3 shadow-(--shadow-pop)"
      >
        No matches for @{trimmed}
      </div>
    );
  }

  return (
    <div
      role="listbox"
      aria-label="Mention suggestions"
      className="flex max-h-[300px] w-full flex-col gap-0.5 overflow-y-auto overscroll-contain rounded-[14px] border border-hair bg-paper-2 p-1.5 shadow-(--shadow-pop)"
    >
      {items.map((item, index) => {
        const prev = items[index - 1];
        const showGroup = !prev || prev.group !== item.group;
        const active = index === activeIndex;
        return (
          <Fragment key={item.id}>
            {showGroup && (
              <div
                aria-hidden="true"
                className="px-2.5 pt-2 pb-1 text-meta font-medium text-ink-3 first:pt-1"
              >
                {GROUP_LABELS[item.group]}
              </div>
            )}
            <button
              type="button"
              role="option"
              aria-selected={active}
              onMouseDown={(event) => event.preventDefault()}
              onMouseEnter={() => onHoverIndex(index)}
              onClick={() => onSelect(item)}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-inset px-2.5 py-1.5 text-left transition-colors",
                active
                  ? "bg-paper text-ink"
                  : "text-ink-2 [@media(hover:hover)]:hover:bg-paper [@media(hover:hover)]:hover:text-ink",
              )}
            >
              <MentionMark item={item} active={active} />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-body font-medium text-ink">{item.label}</span>
                {item.detail && (
                  <span className="truncate text-meta text-ink-3">{item.detail}</span>
                )}
              </span>
              {item.group === "app" && item.status && (
                <span
                  className={cn(
                    "flex-none rounded-full border px-2 py-0.5 text-faint font-medium",
                    item.status === "connected"
                      ? active
                        ? "border-hair bg-paper-2 text-ink-2"
                        : "border-hair bg-paper text-ink-2"
                      : "border-hair-2 text-ink-3",
                  )}
                >
                  {item.status === "connected" ? "Connected" : "Connect"}
                </span>
              )}
            </button>
          </Fragment>
        );
      })}
    </div>
  );
}
