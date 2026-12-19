// Paper & Ink avatar mark for a persistent Teammate, with optional live working indicator.
import { cn } from "../../lib/utils";

export const AVATAR_COLORS = [
  { id: "ink", label: "Ink", cls: "bg-ink text-paper-2" },
  { id: "slate", label: "Slate", cls: "bg-paper-3 text-ink border border-hair" },
  { id: "blue", label: "Grow", cls: "bg-grow text-paper-2" },
  { id: "violet", label: "Soft Ink", cls: "bg-paper-2 text-ink border border-hair" },
  { id: "teal", label: "Soft Grow", cls: "bg-grow-soft text-ink border border-grow-line" },
  { id: "amber", label: "Save", cls: "bg-save text-paper-2" },
  { id: "rose", label: "Soft Save", cls: "bg-save-soft text-ink border border-save-line" },
] as const;

export const AVATAR_SHAPES = [
  { id: "circle", label: "Circle", cls: "rounded-full" },
  { id: "rounded", label: "Rounded", cls: "rounded-[6px]" },
  { id: "square", label: "Square", cls: "rounded-[4px]" },
] as const;

const COLOR_CLASS: Record<string, string> = Object.fromEntries(
  AVATAR_COLORS.map((color) => [color.id, color.cls]),
);

const SHAPE_CLASS: Record<string, string> = Object.fromEntries(
  AVATAR_SHAPES.map((shape) => [shape.id, shape.cls]),
);

const SIZE_CLASS = {
  xs: "size-4 text-[9px]",
  sm: "size-5 text-[10px]",
  md: "size-6 text-[11px]",
  lg: "size-8 text-[13px]",
} as const;

export function TeammateAvatar({
  name,
  color = "ink",
  shape = "circle",
  size = "sm",
  working = false,
  className,
}: {
  name: string;
  color?: string | undefined;
  shape?: string | undefined;
  size?: keyof typeof SIZE_CLASS | undefined;
  working?: boolean | undefined;
  className?: string | undefined;
}) {
  const initial = (name.trim()[0] ?? "T").toUpperCase();
  return (
    <span
      aria-hidden="true"
      className={cn(
        "relative inline-grid flex-none place-items-center font-medium select-none",
        SIZE_CLASS[size],
        COLOR_CLASS[color] ?? COLOR_CLASS.ink,
        SHAPE_CLASS[shape] ?? SHAPE_CLASS.circle,
        className,
      )}
    >
      {initial}
      {working && (
        <span
          data-teammate-working=""
          className="absolute -right-0.5 -bottom-0.5 size-2 rounded-full bg-grow ring-2 ring-paper"
        />
      )}
    </span>
  );
}
