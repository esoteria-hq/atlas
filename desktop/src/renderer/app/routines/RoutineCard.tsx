// The one shape every routine takes on the lane, whoever it belongs to: its icon and its switch,
// its rhythm drawn, its name and what it last did, and its keys along the foot. While a run of it
// is lit on the week strip the card stands up, and while one is being moved the card follows.
import type { ComponentProps, ReactNode } from "react";
import { Plate } from "../../components/plate";
import type { Light } from "../../lib/lights";
import { weekdayIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { cronRhythm, type Rhythm } from "./rhythm";
import { RhythmMark } from "./RhythmMark";
import type { Looks } from "./runs-ahead";
import { type Ghost, lights, useIsLit, usePullOf } from "./week-lit";
import "./routine-card.css";

/** The rhythm a routine shows: the one it is being moved to, while it is. */
function useRhythm(id: string, rhythm: Rhythm | null | undefined): Rhythm | null | undefined {
  const pull = usePullOf(id);
  if (!pull) return rhythm;
  return pull.clock.kind === "cron"
    ? cronRhythm(pull.clock.cron)
    : { kind: "once", at: pull.clock.at };
}

export function RoutineCard({
  id,
  looks,
  waits = false,
  dim = false,
  wide = false,
  rhythm,
  ghost = null,
  now,
  zone,
  corner,
  foot,
  below,
  children,
  className,
  article,
  ...given
}: {
  id: string;
  looks: Looks;
  /** It is stopped until the user does something. */
  waits?: boolean;
  /** Off: its rhythm isn't being kept. */
  dim?: boolean;
  /** Room for a question or a screen. */
  wide?: boolean;
  /** Null for one that keeps no time to draw, its room kept so every name starts on one line;
   * undefined where something else needs the room. */
  rhythm: Rhythm | null | undefined;
  /** Its runs as they would stand, shown while it is pointed at. */
  ghost?: Ghost | null;
  now: Date;
  zone?: string | null | undefined;
  corner?: ReactNode;
  foot: ReactNode;
  below?: ReactNode;
  children: ReactNode;
  className?: string;
  /** What makes the whole card one stop of the keyboard's, named by its own heading. */
  article?: Omit<ComponentProps<"article">, "ref">;
} & { [data: `data-${string}`]: string }) {
  const lit = useIsLit(id);
  const shown = useRhythm(id, rhythm);
  const light: Light = waits ? "amber" : looks.light;
  const Card = article ? "article" : "div";
  return (
    <li
      {...given}
      {...lights(id, ghost)}
      data-of={id}
      data-walk-item={dim ? "" : light}
      className={cn("flex min-h-0 flex-none list-none", wide ? "w-[340px]" : "w-[248px]")}
    >
      <Card
        {...article}
        data-light={looks.light}
        data-lit={lit ? "" : undefined}
        data-dim={dim ? "" : undefined}
        className={cn("routine-card leaf", className)}
      >
        <div className="routine-head">
          <Plate
            icon={looks.icon}
            size="m"
            light={dim ? null : light}
            tone={waits ? "ink" : "paper"}
          />
          <span className="flex min-w-0 items-center gap-1">{corner}</span>
        </div>
        {shown !== undefined && (
          <div className="routine-rhythm">
            <RhythmMark of={shown} size="l" today={weekdayIn(now, zone)} zone={zone} />
          </div>
        )}
        <div className="routine-words">{children}</div>
        {below && <div className="-m-1 min-h-0 overflow-y-auto p-1">{below}</div>}
        {foot && <div className="routine-foot">{foot}</div>}
      </Card>
    </li>
  );
}
