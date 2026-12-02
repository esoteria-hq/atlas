// A mark (old Atlas `.mark`): an icon on a small paper-3 tile, leading a row or a tile. And the
// diamond (old Atlas `.dia`), the brand's one motif: a section's mark and a step's. And the paper
// tile an app's mark sits on (a connector's, the provider's on Home's email offer).
import type { ReactNode } from "react";
import { cn } from "../lib/utils";
import { Icon, type IconName } from "./icon";

/** `done` tints the tile green, as an allowed permission's tick is. */
export function Mark({ icon, done = false }: { icon: IconName; done?: boolean }) {
  return (
    <span
      className={cn(
        "grid size-[38px] flex-none place-items-center rounded-[10px]",
        done ? "bg-done-soft text-done" : "bg-paper-3 text-ink-2",
      )}
    >
      <Icon name={icon} />
    </span>
  );
}

/** An outline in the ink around it; filled when `on`. */
export function Diamond({ on = false, className }: { on?: boolean; className?: string }) {
  return (
    <i
      aria-hidden="true"
      className={cn(
        "inline-block size-[7px] flex-none rotate-45 shadow-[inset_0_0_0_1.2px_currentColor]",
        on && "bg-current",
        className,
      )}
    />
  );
}

const TILE_SIZES = {
  large: "size-12 rounded-[14px]",
  small: "size-7 rounded-[8px]",
  tile: "size-[38px] rounded-[11px]",
} as const;

/** The paper tile a mark sits on: `large` on a drawer, `small` in a line of text, else a tile's.
 * Named by `label` when the mark says something the words beside it don't. */
export function MarkTile({
  size,
  label,
  className,
  children,
}: {
  size: keyof typeof TILE_SIZES;
  label?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
      className={cn(
        TILE_SIZES[size],
        "grid flex-none place-items-center bg-paper text-ink-2",
        className,
      )}
    >
      {children}
    </span>
  );
}
