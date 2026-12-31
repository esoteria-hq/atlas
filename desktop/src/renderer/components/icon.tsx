// One icon: Atlas's own family (icon-paths.ts), at the five sizes it is shown.
import { cn } from "@renderer/lib/utils";
import { PATHS } from "./icon-paths";

export type IconName = keyof typeof PATHS;

export const isIconName = (name: string): name is IconName => Object.hasOwn(PATHS, name);

const SIZES = { xs: 14, s: 16, m: 18, l: 22, xl: 28 } as const;

/** Drawn for 1.5 on its 20-unit grid: about as heavy as the words beside it. The smallest gains a
 * little, so it isn't a faint mark, and the largest loses a little, so it isn't a heavy one. */
const STROKES: Readonly<Record<keyof typeof SIZES, number>> = {
  xs: 1.7,
  s: 1.6,
  m: 1.5,
  l: 1.4,
  xl: 1.3,
};

export type IconSize = keyof typeof SIZES;

/** One icon, decorative: the words beside it name what it means. `solid` fills its body with its
 * own ink, as a chosen place's icon is filled (`.icon`, ui/paper.css). */
export function Icon({
  name,
  size = "m",
  solid = false,
  className,
}: {
  name: IconName;
  size?: IconSize | undefined;
  solid?: boolean;
  className?: string | undefined;
}) {
  const px = SIZES[size];
  return (
    <svg
      className={cn("icon inline-block flex-none", className)}
      width={px}
      height={px}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={STROKES[size]}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-icon={name}
      data-solid={solid || undefined}
      // Constant path data from icon-paths.ts, never anyone's text.
      dangerouslySetInnerHTML={{ __html: PATHS[name] }}
    />
  );
}
