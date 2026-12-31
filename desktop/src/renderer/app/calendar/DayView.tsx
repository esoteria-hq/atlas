// The Calendar's Day: the month's days in one line, the lane of their hours under it, and what
// comes next at the foot.
import { type ReactNode, useState } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { Person } from "../../api/people";
import { comingAfter, startOf } from "./calendar-words";
import { cn } from "../../lib/utils";
import { ComingUp, NextUp } from "./ComingUp";
import { DayLane } from "./DayLane";
import { DayStrip } from "./DayStrip";
import { dayOf, type Zone } from "../../lib/day-clock";
import { planMonth } from "./day-lane";
import type { Span } from "./day-ribbon";
import { useMe } from "./MeetingGuests";
import type { LeafMoves } from "./MeetingLeaf";
import { useDayWalk } from "./use-day-walk";
import type { useCalendarView } from "./use-calendar-view";

export function DayView({
  view,
  d,
  meetings,
  later,
  people,
  now,
  zone,
  state,
  connected,
  open,
  next,
  soon,
  upNext,
  joined,
  making,
  moves,
  onMake,
  over,
}: {
  view: ReturnType<typeof useCalendarView>;
  d: number;
  /** Every meeting known on the month's days and the day either side. */
  meetings: readonly CalendarMeeting[];
  /** The month's and what follows it. */
  later: readonly CalendarMeeting[];
  people: readonly Person[];
  now: number;
  zone: Zone;
  state: "reading" | "failed" | "ready";
  connected: boolean;
  open: CalendarMeeting | null;
  next: CalendarMeeting | null;
  /** The first that starts after now, on whatever day. */
  upNext: CalendarMeeting | null;
  /** How many are still to come, however far the lane is walked: what keeps the rows steady. */
  soon: number;
  joined: ReadonlySet<string>;
  making: Span | null;
  moves: LeafMoves;
  onMake?: ((slot: Span) => void) | undefined;
  /** What stands over the days while there is no calendar. */
  over?: ReactNode;
}) {
  const { y, mo } = view;
  const me = useMe();
  const known = state === "ready" ? meetings : [];
  const [nights, setNights] = useState<ReadonlySet<number>>(new Set());
  const plans = planMonth(y, mo, known, now, zone, nights);
  const chosen = new Date(y, mo, d);
  const bare = !known.some((m) => plans[d]?.allDay.includes(m)) && !plans[d]?.leaves.length;
  const quiet =
    state === "failed"
      ? "Atlas can't reach your calendar"
      : state === "ready" && bare
        ? connected
          ? "Nothing scheduled"
          : "Atlas can't see your day yet"
        : null;
  const { lane, strip, chip, drawn, scrub, mark, pull, showOpen, reach } = useDayWalk({
    plans,
    zone,
    chosen: chosen.getTime(),
    now,
    open,
    upNext,
    asked: !!open && view.open === open.id,
    went: view.went,
    ready: state === "ready",
    onDay: (day) => view.walkTo(day, open?.id ?? "none"),
    onClose: () => open && moves.toggle(open),
  });
  const coming = comingAfter(later, chosen, now, zone);
  /** The next is on a day still ahead of the lane, where the row under it has it already. */
  const behind = !!upNext && coming.some((m) => m.id === upNext.id);
  // What was pressed may be gone once the lane is there, so the meeting has the cursor.
  const goTo = (m: CalendarMeeting) => {
    view.moveTo(dayOf(startOf(m, zone), zone), m.id);
    reach(m.id);
  };
  return (
    <div className="day-view" data-walk="">
      <div className={cn("day-ground", over && "no-calendar")} inert={!!over}>
        <DayStrip
          y={y}
          mo={mo}
          chosen={d}
          plans={plans}
          meetings={known}
          state={state}
          now={now}
          zone={zone}
          strip={strip}
          scrub={scrub}
          mark={mark}
          onPick={(day) => view.pick(day)}
          onMove={view.moveTo}
        />
        {!over && (
          <NextUp m={behind ? null : upNext} on={chosen} now={now} chip={chip} onPick={goTo} />
        )}
        <DayLane
          plans={plans}
          chosen={chosen.getTime()}
          quiet={over ? null : quiet}
          world={{
            now,
            zone,
            me,
            people,
            openId: open?.id ?? null,
            next,
            joined,
            moves: {
              ...moves,
              toggle: (m) => {
                moves.toggle(m);
                if (m.id !== open?.id) showOpen(m.id);
              },
            },
          }}
          making={making}
          lane={lane}
          drawn={drawn}
          pull={pull}
          nights={nights}
          onNight={(key) =>
            setNights((was) => {
              const next = new Set(was);
              if (!next.delete(key)) next.add(key);
              return next;
            })
          }
          onMake={onMake}
        />
      </div>
      {!over && (
        <ComingUp
          rows={soon > 4 ? 2 : 1}
          meetings={coming}
          now={now}
          people={people}
          onPick={goTo}
        />
      )}
      {over}
    </div>
  );
}
