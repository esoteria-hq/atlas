// An icon on its own key: a lit tile with the icon filled in. What stands for a kind of thing where
// a row's small icon is too quiet: a start, a search result, a page's own mark.
import type { Light } from "../lib/lights";
import { cn } from "../lib/utils";
import { lightOfIcon } from "./icon-light";
import { Icon, type IconName, type IconSize } from "./icon";

const PLATES: Readonly<Record<"s" | "m" | "l" | "xl", { box: string; icon: IconSize }>> = {
  s: { box: "size-8 rounded-[10px]", icon: "m" },
  m: { box: "size-10 rounded-[10px]", icon: "l" },
  l: { box: "size-14 rounded-[14px]", icon: "xl" },
  xl: { box: "size-20 rounded-[18px]", icon: "xl" },
};

export function Plate({
  icon,
  size = "s",
  tone = "paper",
  light = lightOfIcon(icon),
  className,
}: {
  icon: IconName;
  size?: keyof typeof PLATES;
  /** `ink`: what waits on the user, or a start. */
  tone?: "paper" | "ink";
  /** The light of the kind of thing it stands for, its icon's own (`icon-light.ts`), for what
   * lights it; at rest it is neutral. */
  light?: Light | null | undefined;
  className?: string | undefined;
}) {
  const { box, icon: drawn } = PLATES[size];
  return (
    <span
      aria-hidden="true"
      data-plate={light ? (tone === "ink" ? "deep" : "light") : tone}
      data-light={light ?? undefined}
      className={cn("plate grid flex-none place-items-center", box, className)}
    >
      <Icon name={icon} size={drawn} solid {...(size === "xl" ? { className: "size-9" } : {})} />
    </span>
  );
}
