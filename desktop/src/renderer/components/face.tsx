// A person with no photo: their initials on a disc in one of the day's inks, lit from their own
// side, both drawn from their name, so one person looks the same everywhere.
import { useStore } from "@nanostores/react";
import type { CSSProperties } from "react";
import { faceLight, markOf } from "../lib/lights";
import { cn } from "../lib/utils";
import { $me, calledMe } from "../store/me";

const FACES = {
  s: { px: 24, text: "text-[10px]" },
  m: { px: 32, text: "text-[11px]" },
  l: { px: 44, text: "text-meta" },
  xl: { px: 72, text: "text-[22px]" },
} as const;

export function Face({
  name: called,
  initials: letters,
  size = "m",
  ring = false,
  className,
}: {
  name: string;
  /** The letters, where the caller already worked them out. */
  initials: string;
  size?: keyof typeof FACES;
  /** In a stack: a ring of the page's paper, so the face under it isn't cut into its letters. */
  ring?: boolean;
  className?: string | undefined;
}) {
  const me = useStore($me);
  const mine = calledMe(me, called) ? me : null;
  const name = mine?.name ?? called;
  const initials = mine?.initials ?? letters;
  const { px, text } = FACES[size];
  const mark = markOf(name || initials);
  const turn = 120 + (mark % 120);
  const light: CSSProperties & Record<`--${string}`, string> = {
    width: px,
    height: px,
    "--face-turn": `${turn}deg`,
  };
  return (
    <span
      aria-hidden="true"
      data-face=""
      data-large={px >= 44 ? "" : undefined}
      data-light={faceLight(name || initials)}
      className={cn(
        "face relative grid flex-none place-items-center overflow-hidden rounded-full font-medium select-none",
        text,
        ring && "ring-2 ring-paper-2",
        className,
      )}
      style={light}
    >
      <span className="relative leading-none tracking-[-0.01em]">{initials}</span>
    </span>
  );
}

/** A day, as the leaf torn off a calendar. */
export function DayLeaf({ day, over }: { day: string; over: string }) {
  return (
    <span
      aria-hidden="true"
      data-day-leaf=""
      className="grid size-8 flex-none grid-rows-[11px_1fr] overflow-hidden rounded-[10px] bg-paper-2 text-center text-ink shadow-(--shadow-card)"
    >
      <span className="bg-ink text-[10px] leading-[11px] font-medium tracking-[-0.02em] text-paper-2">
        {over}
      </span>
      <span className="self-center text-[13px] leading-none font-medium">{day}</span>
    </span>
  );
}
