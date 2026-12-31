// Atlas at work, in its own mark: the figure of ink dots the orb and every teammate are drawn in,
// printed a few dots at a time as steps finish, and whole once the work is done. In a teammate's
// chat it is theirs.
import { createContext, use } from "react";
import { cn } from "../../lib/utils";
import { markOf, TEAMMATE_MARKS } from "../teammates/teammate-marks";
import "./hand.css";

/** The mark of whoever the chat is with (`avatar_color`); Atlas's own where none is said. */
export const ChatMark = createContext<string | null>(null);

/** How many steps print a whole mark, bar the dots kept back until the work is done. */
const STEPS_TO_FILL = 6;

const dotsPerStep = (dots: number) => Math.max(1, Math.round(dots / STEPS_TO_FILL));

/** How many of `dots` are printed after `done` steps: never all of them while work goes on. */
function printedDots(dots: number, done: number, working: boolean): number {
  if (!working) return dots;
  const each = dotsPerStep(dots);
  return Math.min(dots - each, done * each);
}

export function WorkMark({
  done,
  working,
  className,
}: {
  /** Steps finished so far. */
  done: number;
  working: boolean;
  className?: string | undefined;
}) {
  const id = markOf(use(ChatMark));
  const { dots } = TEAMMATE_MARKS.find((mark) => mark.id === id) ?? TEAMMATE_MARKS[0];
  const printed = printedDots(dots.length, done, working);
  const next = working ? printed + dotsPerStep(dots.length) : printed;
  return (
    <svg
      viewBox="-10.5 -10.5 21 21"
      fill="currentColor"
      aria-hidden="true"
      data-work-mark={working ? "working" : "done"}
      data-printed={printed}
      className={cn("work-mark size-[18px] flex-none", className)}
    >
      {dots.map(([x, y, r], index) => (
        <circle
          key={`${x},${y}`}
          cx={x.toFixed(2)}
          cy={y.toFixed(2)}
          r={r * 1.12}
          data-dot={index < printed ? "ink" : index < next ? "next" : "open"}
        />
      ))}
    </svg>
  );
}
