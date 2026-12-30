// A bar of halftone dots with a handle to pull along it: each column of dots a little larger than
// the one before, so more looks like more. The range under the hand is the real control.
import { type ComponentProps, type CSSProperties, type PointerEvent, useState } from "react";
import { cn } from "../lib/utils";

const PITCH = 10;

function dotsOf(columns: number, rows: number) {
  return Array.from({ length: columns }, (_, x) =>
    Array.from({ length: rows }, (_, y) => {
      const along = x / (columns - 1);
      const fromMiddle = Math.abs(y - (rows - 1) / 2) / ((rows - 1) / 2);
      return {
        x: (x + (y % 2) / 2 + 0.25) * PITCH,
        y: (y + 0.5) * PITCH,
        r: Math.max(0, (0.5 + along * 3.7) * (1 - fromMiddle * (1 - along) * 0.9)),
        along,
      };
    }),
  ).flat();
}

/** Its place between ice and amber, which it takes while the hand is on the bar. */
const litAt = (along: number): CSSProperties & Record<`--${string}`, string> => ({
  "--lit": `color-mix(in oklab, var(--amber) ${Math.round(along * 100)}%, var(--ice))`,
});

export function DotBar({
  columns,
  rows,
  share,
  inkAt,
  className,
  ...range
}: {
  columns: number;
  rows: number;
  /** Where the handle stands, 0 at the left end to 1 at the right. */
  share: number;
  /** How strongly the dots this far along are inked, 0 to 1, with the tick at `upTo`: where the
   * hand
   * has it while it is pulled. */
  inkAt: (along: number, upTo: number) => number;
  className?: string;
} & Omit<ComponentProps<"input">, "type" | "className">) {
  const dots = dotsOf(columns, rows);
  // The tick is under the hand while it is pulled, and goes to the nearest stop when it is let go.
  const [hand, setHand] = useState<number | null>(null);
  const upTo = hand ?? share;
  const follow = (event: PointerEvent<HTMLInputElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    setHand(Math.min(1, Math.max(0, (event.clientX - box.left - 6) / Math.max(1, box.width - 12))));
  };
  return (
    <div className={cn("group/bar relative text-ink", className)}>
      <svg
        viewBox={`0 0 ${columns * PITCH} ${rows * PITCH}`}
        aria-hidden="true"
        className="block w-full"
      >
        {dots.map((dot, i) => (
          <circle
            key={i}
            cx={dot.x}
            cy={dot.y}
            r={dot.r}
            fill="currentColor"
            className="transition-[opacity,fill] duration-200 data-chosen:group-hover/bar:fill-(--lit) data-chosen:group-hover/bar:opacity-90 motion-reduce:transition-none"
            data-chosen={dot.along <= upTo + 0.01 ? "" : undefined}
            style={litAt(dot.along)}
            opacity={inkAt(dot.along, upTo)}
          />
        ))}
      </svg>
      <span
        aria-hidden="true"
        style={{ left: `${upTo * 100}%` }}
        className="absolute -inset-y-1 w-1 -translate-x-1/2 rounded-full bg-ink ring-2 ring-paper-2 transition-[left] duration-200 ease-paper group-has-[:focus-visible]/bar:outline-2 group-has-[:focus-visible]/bar:outline-offset-2 group-has-[:focus-visible]/bar:outline-ink motion-reduce:transition-none"
      />
      <input
        type="range"
        {...range}
        onPointerDown={(event) => {
          range.onPointerDown?.(event);
          if (event.button === 0 && !range.disabled) follow(event);
        }}
        onPointerMove={(event) => {
          range.onPointerMove?.(event);
          if (hand !== null) follow(event);
        }}
        onPointerUp={(event) => {
          setHand(null);
          range.onPointerUp?.(event);
        }}
        onPointerCancel={(event) => {
          setHand(null);
          range.onPointerCancel?.(event);
        }}
        className="absolute -inset-x-1.5 -inset-y-3 m-0 w-[calc(100%+12px)] cursor-grab opacity-0 active:cursor-grabbing disabled:cursor-default"
      />
    </div>
  );
}
