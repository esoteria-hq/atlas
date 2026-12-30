// Words not read yet, or that aren't there: lines of them printed in dots, so a
// cover is never a blank page. Decorative.
import { cn } from "../../lib/utils";
import { type Dots, halftone } from "./halftone";

const WIDE = 132;
const PITCH = 2.3;
/** A heading's height, a line's, and the room under each. */
const HEAD = { high: 7, under: 7 };
const LINE = { high: 4, under: 5 };

interface Printed {
  readonly dots: readonly Dots[];
  readonly high: number;
}

const printed = new Map<string, Printed>();

function print(lines: readonly number[], headed: boolean): Printed {
  const key = `${headed} ${lines.join(" ")}`;
  const held = printed.get(key);
  if (held) return held;
  let down = 0;
  const bars = lines.map((long, i) => {
    const { high, under } = headed && i === 0 ? HEAD : LINE;
    const bar = { from: down, to: down + high, long: long * WIDE, dark: headed && i === 0 };
    down += high + under;
    return bar;
  });
  const high = down;
  const dots = halftone(WIDE, high, PITCH, (x, y) => {
    const bar = bars.find((one) => y >= one.from && y <= one.to);
    if (!bar || x > bar.long) return 0;
    // Each line runs out as a pen does, darkest where it starts.
    return (bar.dark ? 0.8 : 0.42) * (1 - 0.45 * (x / bar.long) ** 2);
  });
  const made = { dots, high };
  printed.set(key, made);
  return made;
}

export function TextLines({
  lines,
  headed = false,
  className,
}: {
  /** How long each line is, of the whole width. */
  lines: readonly number[];
  /** Its first line is a heading. */
  headed?: boolean;
  className?: string;
}) {
  const { dots, high } = print(lines, headed);
  return (
    <svg
      aria-hidden="true"
      data-text-lines=""
      viewBox={`0 0 ${WIDE} ${high}`}
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      className={cn("block w-full flex-none", className)}
    >
      {dots.map((one) => (
        <path key={one.width} d={one.d} strokeWidth={one.width} />
      ))}
    </svg>
  );
}
