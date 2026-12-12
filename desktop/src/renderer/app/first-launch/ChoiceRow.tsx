// A row of a first launch's choice (Choose your AI, Connect mail and calendar).
import type { ReactNode } from "react";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

export function ChoiceRow({
  mark,
  title,
  badge,
  says,
  note,
  ready = false,
  open,
  onToggle,
  drawer,
  children,
}: {
  mark: ReactNode;
  title: string;
  badge?: ReactNode;
  says: ReactNode;
  note?: ReactNode;
  ready?: boolean;
  open?: boolean;
  onToggle?: (() => void) | undefined;
  drawer?: ReactNode;
  children?: ReactNode;
}) {
  const content = (
    <>
      <span
        aria-hidden="true"
        className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2"
      >
        {mark}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex flex-wrap items-center gap-2">
          <span className="text-body font-medium text-ink">{title}</span>
          {badge}
        </span>
        <span className={cn("text-meta", ready ? "text-done" : "text-ink-3")}>{says}</span>
        {note}
      </span>
    </>
  );

  return (
    <li aria-label={title} className="border-b border-hair-2 text-left last:border-b-0">
      <div className="flex items-center gap-3 px-4 py-3.5">
        {onToggle ? (
          <button
            data-raw="row"
            type="button"
            aria-expanded={open}
            onClick={onToggle}
            className="flex min-w-0 flex-1 items-center gap-3 text-left outline-none"
          >
            {content}
            {children === undefined && (
              <Icon
                name="chev"
                size="xs"
                className={cn(
                  "flex-none text-ink-3 transition-transform",
                  open && "rotate-90 text-ink",
                )}
              />
            )}
          </button>
        ) : (
          <div className="flex min-w-0 flex-1 items-center gap-3">{content}</div>
        )}
        {children}
      </div>
      {open && drawer && (
        <div className="border-t border-hair-2 bg-paper px-4 py-3.5">{drawer}</div>
      )}
    </li>
  );
}
