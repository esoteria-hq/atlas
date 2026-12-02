// A box of several lines (old Atlas paper's field): paper with a hairline, the ink ring when it has
// focus. An approval card's email body is edited in one. No resize grip: it grows with its text
// (R83).
import type { ComponentProps } from "react";
import { cn } from "@renderer/lib/utils";

const VARIANTS = {
  default: "rounded-inset bg-paper-2 py-2 leading-[1.5]",
  /** Set into the page's paper on a sheet, in the sheet's own line height: a Memory line edited
   * where it stood. */
  paper: "rounded-[6px] bg-paper py-2.5 leading-[inherit]",
} as const;

const SIZES = {
  default: "min-h-16 resize-none",
  /** Three lines at least, dragged taller: words kept for the record (a drawer's, a Memory line's). */
  lines: "min-h-[calc(3lh+16px)] resize-y",
  /** Three lines at least, growing with its words: a Memory selling line's edit. */
  grows: "min-h-[calc(3lh+16px)] resize-y [field-sizing:content]",
} as const;

export function Textarea({
  className,
  changed = false,
  variant = "default",
  size = "default",
  ...props
}: ComponentProps<"textarea"> & {
  /** Atlas's newest revision changed these words: they sit on the work tint, as a `<mark>` does. */
  changed?: boolean;
  variant?: keyof typeof VARIANTS;
  size?: keyof typeof SIZES;
}) {
  return (
    <textarea
      className={cn(
        "w-full px-3 text-[0.875rem] text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-50",
        VARIANTS[variant],
        SIZES[size],
        changed && "bg-paper-3",
        className,
      )}
      {...props}
    />
  );
}
