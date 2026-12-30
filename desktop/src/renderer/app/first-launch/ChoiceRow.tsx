// A row of a first launch's choice (Choose your AI, Connect mail and calendar).
import type { ReactNode } from "react";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

export function ChoiceRow({
  mark,
  logo = true,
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
  /** The mark is a company's logo, which stands on a tile; an icon stands bare. */
  logo?: boolean;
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
        className={cn(
          "grid size-10 flex-none place-items-center",
          logo ? "plate relative rounded-[10px] text-ink [&>*]:relative" : "text-ink-2",
        )}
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
      <div className="group flex min-h-[68px] items-center gap-3.5 py-3">
        {onToggle ? (
          <button
            data-raw="row"
            type="button"
            aria-expanded={open}
            onClick={onToggle}
            className="flex min-w-0 flex-1 items-center gap-3.5 text-left outline-none"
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
          <div className="flex min-w-0 flex-1 items-center gap-3.5">{content}</div>
        )}
        {children}
      </div>
      {open && drawer && (
        <div className="mb-3.5 rounded-paper-2 bg-paper px-4 py-3.5">{drawer}</div>
      )}
    </li>
  );
}
