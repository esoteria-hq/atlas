// A routine's rhythm, drawn: the week as seven days from Monday, each day midnight at the top and
// midnight at the foot, with a mark where the routine runs. The words beside it say the same.
import type { CSSProperties } from "react";
import { DayLeaf } from "../../components/face";
import { Icon, type IconName } from "../../components/icon";
import { dateIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import type { Rhythm } from "./rhythm";

const MONDAY_FIRST = [1, 2, 3, 4, 5, 6, 0] as const;
/** More runs in a day than this read as a stretch of it, not as marks. */
const MARKS_MOST = 4;

const SOURCE_ICON: readonly (readonly [RegExp, IconName])[] = [
  [/github/, "eng"],
  [/mail|imessage/, "mail"],
  [/calendar|meet|transcripts/, "cal"],
  [/slack|chat|teams/, "chat"],
  [/drive|file|note|obsidian/, "file"],
  [/linear/, "list"],
  [/webhook/, "link"],
];

const sourceIcon = (source: string): IconName =>
  SOURCE_ICON.find(([of]) => of.test(source))?.[1] ?? "wave";

/** A day's place in the week, which its light waits for as it passes along the card. */
const nth = (day: number): CSSProperties & Record<`--${string}`, number> => ({ "--day": day });

const INITIALS = ["S", "M", "T", "W", "T", "F", "S"] as const;

function Week({
  days,
  at,
  large,
  today,
}: {
  days: readonly number[];
  at: readonly number[];
  large: boolean;
  today: number | undefined;
}) {
  const first = at[0] ?? 0;
  const last = at.at(-1) ?? first;
  const marks =
    at.length > MARKS_MOST ? [{ from: first, to: last }] : at.map((t) => ({ from: t, to: t }));
  const high = large ? 12 : 25;
  return (
    <span className={cn("flex", large ? "h-full w-full gap-1.5" : "gap-[3px]")}>
      {MONDAY_FIRST.map((day, along) => {
        const runs = days.includes(day);
        const column = (
          <span
            key={day}
            data-day={day}
            data-runs={runs ? "" : undefined}
            className={cn(
              "relative",
              large ? "min-h-0 w-full flex-1 rounded-[6px]" : "h-8 w-2 rounded-[4px]",
              large ? "bg-ink/5" : runs ? "bg-hair" : "bg-paper-3",
              !large && day === 6 && "ml-[3px]",
            )}
          >
            {runs &&
              marks.map(({ from, to }) => (
                <i
                  key={from}
                  className={cn(
                    "absolute inset-x-0",
                    large ? "rhythm-run min-h-2.5 rounded-[4px]" : "min-h-2 rounded-[4px] bg-ink",
                  )}
                  data-today={day === today ? "" : undefined}
                  // The mark's own height is kept inside the day, midnight at either end.
                  style={{
                    top: `${from * (100 - high)}%`,
                    height: `${(to - from) * (100 - high)}%`,
                    ...nth(along),
                  }}
                />
              ))}
          </span>
        );
        if (!large) return column;
        return (
          <span key={day} className="flex min-w-0 flex-1 flex-col items-center gap-1">
            {column}
            <span
              className={cn(
                "routine-initial text-[11px] leading-3.5",
                day === today ? "font-bold text-ink" : "text-ink-3",
              )}
            >
              {INITIALS[day]}
            </span>
          </span>
        );
      })}
    </span>
  );
}

function Month({ days, large }: { days: readonly number[]; large: boolean }) {
  return (
    <span
      className={cn(
        "grid",
        large ? "grid-cols-[repeat(11,8px)] gap-1.5" : "grid-cols-[repeat(8,5px)] gap-[3px]",
      )}
    >
      {Array.from({ length: 31 }, (_, i) => (
        <i
          key={i}
          className={cn(
            "rounded-full",
            large ? "size-2" : "size-[5px]",
            !days.includes(i + 1) ? "bg-hair" : large ? "rhythm-run relative" : "bg-ink",
          )}
        />
      ))}
    </span>
  );
}

/** A meeting as a block of time, and the brief as the mark on one side of it. */
function AroundMeeting({ side, large }: { side: "before" | "after"; large: boolean }) {
  return (
    <span
      className={cn(
        "flex items-center",
        large ? "gap-2" : "gap-1.5",
        side === "after" && "flex-row-reverse",
      )}
    >
      <i className={cn("rounded-full", large ? "rhythm-run relative size-3" : "size-2 bg-ink")} />
      <i className={cn("border-t-2 border-dotted border-ink-4", large ? "w-8" : "w-3")} />
      <i
        className={cn(
          "bg-paper-3 shadow-[inset_0_0_0_1px_var(--color-hair)]",
          large ? "h-12 w-20 rounded-[10px]" : "h-8 w-8 rounded-[6px]",
        )}
      />
    </span>
  );
}

export function RhythmMark({
  of,
  size = "s",
  today,
  zone,
}: {
  of: Rhythm | null;
  /** `l` fills the box it stands in, in the ink of what is round it, with the days named. */
  size?: "s" | "l";
  /** The day of the week it is, marked in the large one. */
  today?: number;
  /** The user's own clock, which a one-off's day is said on. */
  zone?: string | null | undefined;
}) {
  if (!of) return null;
  const large = size === "l";
  const once = of.kind === "once" ? of.at : null;
  return (
    <span
      aria-hidden="true"
      data-rhythm={of.kind}
      className={cn(
        "flex flex-none items-center",
        large ? "h-full w-full" : "w-[76px] justify-center",
      )}
    >
      {of.kind === "week" ? (
        <Week days={of.days} at={of.at} large={large} today={today} />
      ) : of.kind === "month" ? (
        <Month days={of.days} large={large} />
      ) : of.kind === "meeting" ? (
        <AroundMeeting side={of.side} large={large} />
      ) : of.kind === "event" ? (
        <Icon name={sourceIcon(of.source)} size={large ? "xl" : "l"} className="text-ink-2" />
      ) : (
        once !== null && (
          <DayLeaf
            day={dateIn(once, zone, { day: "numeric" })}
            over={dateIn(once, zone, { month: "short" })}
          />
        )
      )}
    </span>
  );
}
