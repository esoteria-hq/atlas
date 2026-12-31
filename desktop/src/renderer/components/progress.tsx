// How far along something is: a line that fills from ice to amber. It is only the drawing: what it
// stands in says the rest.
import type { CSSProperties } from "react";
import { cn } from "../lib/utils";

export function Progress({
  share,
  failed = false,
  className,
}: {
  /** 0 to 1; none while how far along isn't known. */
  share?: number | undefined;
  failed?: boolean;
  className?: string | undefined;
}) {
  const at: CSSProperties & Record<`--${string}`, string | number> = {
    "--along": Math.min(1, Math.max(0, share ?? 0)),
    ...(failed ? { "--line-ink": "var(--color-warn)" } : {}),
  };
  return (
    <span
      aria-hidden="true"
      data-goes={share === undefined ? "" : undefined}
      className={cn("line", className)}
      style={at}
    >
      <i />
    </span>
  );
}
