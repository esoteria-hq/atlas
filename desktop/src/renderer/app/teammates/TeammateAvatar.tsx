// Solid circular avatar mark for a persistent Teammate, with optional live working indicator.
import { cn } from "../../lib/utils";

export const AVATAR_COLORS = [
  { id: "graphite", label: "Graphite" },
  { id: "cobalt", label: "Cobalt" },
  { id: "sky", label: "Sky" },
  { id: "teal", label: "Teal" },
  { id: "emerald", label: "Emerald" },
  { id: "amber", label: "Amber" },
  { id: "orange", label: "Tangerine" },
  { id: "crimson", label: "Crimson" },
  { id: "orchid", label: "Orchid" },
  { id: "violet", label: "Violet" },
] as const;

export type TeammateColorId = (typeof AVATAR_COLORS)[number]["id"];

const COLOR_MAP: Readonly<Record<string, TeammateColorId>> = {
  graphite: "graphite",
  cobalt: "cobalt",
  sky: "sky",
  teal: "teal",
  emerald: "emerald",
  amber: "amber",
  orange: "orange",
  crimson: "crimson",
  orchid: "orchid",
  violet: "violet",
  ink: "graphite",
  slate: "graphite",
  gray: "graphite",
  black: "graphite",
  blue: "cobalt",
  cyan: "sky",
  green: "emerald",
  yellow: "amber",
  brown: "amber",
  red: "crimson",
  rose: "crimson",
  coral: "crimson",
  magenta: "orchid",
};

export function resolveAvatarColor(color?: string | null): TeammateColorId {
  if (!color) return "graphite";
  return COLOR_MAP[color] ?? "graphite";
}

const SIZE_CLASS = {
  xs: "size-4 text-[9px]",
  sm: "size-5 text-[10px]",
  md: "size-6 text-[11px]",
  lg: "size-8 text-[13px]",
  xl: "size-11 text-[18px]",
} as const;

export function TeammateAvatar({
  name,
  color = "graphite",
  size = "sm",
  working = false,
  className,
}: {
  name: string;
  color?: string | undefined;
  size?: keyof typeof SIZE_CLASS | undefined;
  working?: boolean | undefined;
  className?: string | undefined;
}) {
  const initial = (name.trim()[0] ?? "T").toUpperCase();
  const resolved = resolveAvatarColor(color);
  return (
    <span
      aria-hidden="true"
      data-teammate-color={resolved}
      data-avatar-size={size}
      className={cn(
        "relative inline-grid flex-none place-items-center rounded-full font-medium select-none",
        SIZE_CLASS[size],
        className,
      )}
    >
      {initial}
      {working && (
        <span
          data-teammate-working=""
          className={cn(
            "absolute animate-pulse rounded-full bg-grow ring-2 ring-paper",
            size === "xl" ? "right-0 bottom-0 size-2.5" : "-right-0.5 -bottom-0.5 size-2",
          )}
        />
      )}
    </span>
  );
}
