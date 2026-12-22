// The one dropdown a form asks with: the system's own list behind the app's field and chevron, so
// a choice looks the same on every page, and the keyboard, a screen reader and the Mac's own menu
// work as they do anywhere. `className` says only where it sits and how wide it is.
import type { ComponentProps } from "react";
import { cn } from "@renderer/lib/utils";
import { Icon } from "../icon";

const LOOKS = {
  /** White with a hairline, as a window's field. */
  line: "rounded-inset bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]",
  /** No surface: the frame around it is the field. */
  bare: "bg-transparent",
} as const;

const SIZES = {
  default: "h-9 pr-8 pl-3 text-body",
  /** In a row beside a switch or a line of small words. */
  sm: "h-8 pr-7 pl-2.5 text-meta",
} as const;

export function Select({
  className,
  look = "line",
  size = "default",
  ...props
}: Omit<ComponentProps<"select">, "size"> & {
  look?: keyof typeof LOOKS;
  size?: keyof typeof SIZES;
}) {
  return (
    <span className={cn("relative inline-flex max-w-full min-w-0 items-center", className)}>
      <select
        className={cn(
          "w-full min-w-0 appearance-none truncate text-ink outline-none focus-visible:outline-2 focus-visible:outline-ink disabled:text-ink-3",
          look === "bare" ? "h-9 pr-6 text-body" : SIZES[size],
          LOOKS[look],
        )}
        {...props}
      />
      <Icon
        name="down"
        size="xs"
        className={cn(
          "pointer-events-none absolute size-2.5 text-ink-3",
          look === "bare" ? "right-0.5" : "right-2.5",
        )}
      />
    </span>
  );
}
