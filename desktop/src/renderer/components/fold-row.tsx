// Shared flat list row primitives used by Home and What Atlas did.
import { type ReactNode, useId } from "react";
import { nextFrame } from "../lib/timers";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { ROVING_ROW } from "./use-roving-list";

export const ROW_BUTTON = cn(
  "group flex w-full items-center gap-3 rounded-[10px] px-3 text-left transition-[color,background-color,transform] duration-150 ease-paper hover:bg-paper/70",
  "active:scale-[0.98] active:duration-[var(--dur-tap)] motion-reduce:active:scale-100",
  "[:root[data-keyboard]_&:focus-visible]:relative [:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper-2 [:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)]",
  "[:root[data-keyboard]_&:focus-visible>div]:border-transparent",
);

export const ROW_TIME =
  "tabular-nums opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100";

export const ROW_ITEM = "[&:has(:focus-visible)+li>button>div]:border-transparent";

export const INSET_LINE =
  "flex min-w-0 flex-1 items-center gap-3 self-stretch border-t border-hair-2 [li:first-child_&]:border-t-0";

function revealed(scope: Element, before: ReadonlySet<Element>): HTMLElement | undefined {
  return [...scope.querySelectorAll<HTMLElement>("[data-roving]")].find(
    (row) => !before.has(row) && !row.closest("[hidden], [inert]"),
  );
}

export function FoldRow({
  words,
  figure,
  onOpen,
  expanded,
  controls,
  indent = true,
  label,
  description,
  disabled = false,
  mark,
}: {
  words: ReactNode;
  figure?: string | null;
  onOpen: () => void;
  expanded?: boolean;
  controls?: string;
  indent?: boolean;
  label?: string;
  description?: string;
  disabled?: boolean;
  mark?: "arrow" | "chevron" | "down";
}) {
  const described = useId();
  const shownMark = mark ?? (expanded !== undefined ? "chevron" : "arrow");
  return (
    <li className={cn(ROW_ITEM, !indent && "-mx-3")} data-fold-row="">
      <button
        data-raw="row"
        type="button"
        {...ROVING_ROW}
        aria-expanded={expanded}
        aria-controls={controls}
        aria-label={label}
        aria-describedby={description ? described : undefined}
        title={description}
        disabled={disabled}
        onClick={(event) => {
          // A click's `detail` is 0 when pressed by key.
          const scope = event.currentTarget.closest("main") ?? document.body;
          const before =
            event.detail === 0 ? new Set(scope.querySelectorAll("[data-roving]")) : null;
          onOpen();
          if (before) nextFrame(() => nextFrame(() => revealed(scope, before)?.focus()));
        }}
        className={cn(
          ROW_BUTTON,
          "text-meta text-ink-2 enabled:hover:text-ink disabled:text-ink-3",
        )}
      >
        {indent && <span aria-hidden="true" className="size-6 flex-none" />}
        <div className={cn(INSET_LINE, "min-h-11 justify-between py-2")}>
          <span className="flex min-w-0 items-center gap-1">
            {words}
            {shownMark !== "arrow" && (
              <Icon
                name={shownMark === "down" || expanded ? "down" : "chev"}
                size="xs"
                className="flex-none"
              />
            )}
          </span>
          {shownMark === "arrow" && (
            <span className="flex items-baseline gap-3">
              {figure && <span className="font-medium text-ink tabular-nums">{figure}</span>}
              <span aria-hidden="true">→</span>
            </span>
          )}
        </div>
      </button>
      {description && (
        <span id={described} hidden>
          {description}
        </span>
      )}
    </li>
  );
}
