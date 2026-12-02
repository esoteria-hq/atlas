// A status chip: an outline in its meaning's ink (paper.css `.chip`). Solid ink belongs to the
// primary key, so a chip is never filled.
import type { ReactNode } from "react";
import { cn } from "@renderer/lib/utils";

const TONES = {
  plain: "",
  grow: "chip-grow",
  save: "chip-save",
  ink: "chip-ink",
  ok: "chip-ok",
  work: "chip-work",
} as const;

export function Chip({
  tone = "plain",
  children,
  className,
}: {
  /** grow and save mark a book; work, Atlas working; ink, a status that stands out; ok, done. */
  tone?: keyof typeof TONES;
  children: ReactNode;
  className?: string;
}) {
  return <span className={cn("chip", TONES[tone], className)}>{children}</span>;
}
