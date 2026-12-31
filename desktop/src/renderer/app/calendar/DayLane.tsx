// The Calendar's day as a place to walk: its hours run left to right, what has gone is print, each
// meeting stands at its hour, and going on past the evening is tomorrow. A free hour under the
// pointer offers itself; pressed, or pulled as long as it should last, it is a new meeting.
import { Fragment, type CSSProperties, type PointerEvent, type RefObject, useState } from "react";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { awayWord, daysFrom, endOf, startOf, timeSpan } from "./calendar-words";
import { clockIn } from "../../lib/day-clock";
import { type DayPlan, HOUR_PX, lengthOfLane, NIGHT_PX, timeIn } from "./day-lane";
import { hourOn, type Span } from "./day-ribbon";
import { useFreeHour } from "./free-hour";
import { type LeafWorld, MeetingLeaf } from "./MeetingLeaf";
import "./lane.css";

/** How wide an hour's name, the clock and a time said over the hours are. */
const NAME_PX = 40;
const CLOCK_PX = 72;
const SAID_PX = 126;

const hourWords = (hour: number) => {
  const h = hour % 24;
  return h === 0 ? "midnight" : `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`;
};

export function DayLane({
  plans,
  chosen,
  quiet,
  world,
  making,
  lane,
  drawn,
  pull,
  nights,
  onNight,
  onMake,
}: {
  plans: readonly DayPlan[];
  /** The chosen day's midnight. */
  chosen: number;
  /** What the chosen day says when nothing stands on it. */
  quiet: string | null;
  world: LeafWorld;
  /** The time the New meeting form is open on. */
  making: Span | null;
  lane: RefObject<HTMLDivElement | null>;
  /** The days near enough to draw. */
  drawn: readonly DayPlan[];
  /** Takes hold of the lane by its hours. */
  pull: (event: PointerEvent<HTMLElement>) => void;
  /** The nights whose hours are open, each by the day before it, and a press on one. */
  nights: ReadonlySet<number>;
  onNight: (key: number) => void;
  /** Absent where the user can't make a meeting. */
  onMake?: ((slot: Span) => void) | undefined;
}) {
  return (
    <div className="day-lane">
      <div ref={lane} className="lane-view" role="region" aria-label="Your days" tabIndex={-1}>
        <div className="lane-ground" style={{ width: lengthOfLane(plans) }}>
          {drawn.map((plan) => (
            <Fragment key={plan.key}>
              <Day
                plan={plan}
                chosen={plan.key === chosen}
                quiet={plan.key === chosen ? quiet : null}
                world={world}
                making={making}
                pull={pull}
                onMake={onMake}
              />
              {plan !== plans.at(-1) && (
                <Night plan={plan} open={nights.has(plan.key)} onTurn={() => onNight(plan.key)} />
              )}
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}

/** The gap a night is folded into: pressed, its hours open on both sides of it, and fold again. */
function Night({ plan, open, onTurn }: { plan: DayPlan; open: boolean; onTurn: () => void }) {
  const day = plan.date.toLocaleDateString("en-US", { weekday: "long" });
  const words = open ? `Fold ${day} night` : `Open ${day} night`;
  return (
    <div className="lane-night" style={{ left: plan.x + plan.width, width: NIGHT_PX }}>
      <button
        type="button"
        data-raw="tile"
        aria-expanded={open}
        aria-label={words}
        title={words}
        onClick={onTurn}
      >
        <Icon name="moon" size="s" solid={open} />
      </button>
    </div>
  );
}

function Day({
  plan,
  chosen,
  quiet,
  world,
  making,
  pull,
  onMake,
}: {
  plan: DayPlan;
  chosen: boolean;
  quiet: string | null;
  world: LeafWorld;
  making: Span | null;
  pull: (event: PointerEvent<HTMLElement>) => void;
  onMake: ((slot: Span) => void) | undefined;
}) {
  const { now, zone, openId } = world;
  const { date, from, to, start: dayFrom, end: dayTo } = plan;
  const away = daysFrom(dayFrom, now, zone);
  const across = (t: number) => (hourOn(date, t, zone) - from) * HOUR_PX;
  const gone = now >= dayTo ? plan.width : now <= dayFrom ? 0 : across(now);
  const [lit, setLit] = useState<string | null>(null);
  const { slot, hand } = useFreeHour(
    {
      start: timeIn(plan, 0, zone),
      end: timeIn(plan, plan.width, zone),
      meetings: plan.leaves.map((leaf) => leaf.m),
      now,
    },
    ({ clientX }, ground) => timeIn(plan, clientX - ground.left, zone),
    onMake,
  );
  const made = making && making.start >= dayFrom && making.start < dayTo ? making : null;
  const shown = made ?? slot;
  const litLeaf = shown ? undefined : plan.leaves.find((leaf) => leaf.m.id === lit);
  const said: Span | null =
    shown ?? (litLeaf ? { start: startOf(litLeaf.m, zone), end: endOf(litLeaf.m, zone) } : null);
  const today = away === 0;
  const hours = Array.from({ length: to - from + 1 }, (_, i) => from + i);
  /** What stands over the hours, and so which of their names give way. */
  const over = [
    ...(today ? [gone - CLOCK_PX / 2] : []),
    ...(said ? [across(said.start) - 8] : []),
  ].map((at, i) => [at, at + (i === 0 && today ? CLOCK_PX : SAID_PX)] as const);
  const clockHidden =
    !!said &&
    across(said.start) - 8 < gone + CLOCK_PX / 2 &&
    across(said.start) + SAID_PX > gone - CLOCK_PX / 2;
  const rows: CSSProperties & Record<"--rows", number> = { "--rows": plan.rows };
  const full = date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  return (
    <section
      role={chosen ? "complementary" : "group"}
      aria-label={chosen ? "The day" : full}
      className={cn("lane-day", plan.leaves.some((leaf) => leaf.m.id === openId) && "has-open")}
      style={{ left: plan.x, width: plan.width }}
    >
      <div className="lane-name">
        <h2>
          {date.toLocaleDateString("en-US", { weekday: "long" })} {date.getDate()}
        </h2>
        {quiet && (
          <p data-day-empty="" className="m-0 text-meta text-ink-3">
            {quiet}
          </p>
        )}
        {away !== 0 && <span className="text-meta text-ink-3">{awayWord(away)}</span>}
        {plan.allDay.map((m) => (
          <MeetingLeaf key={m.id} m={m} world={world} />
        ))}
      </div>
      <div aria-hidden="true" className="lane-hours" onPointerDown={pull}>
        {hours.map((hour) => (
          <span
            key={hour}
            hidden={over.some(([start, end]) => {
              const x = (hour - from) * HOUR_PX - (hour === to ? NAME_PX : 0);
              return x + NAME_PX > start && x < end;
            })}
            style={{ left: (hour - from) * HOUR_PX }}
          >
            {hourWords(hour)}
          </span>
        ))}
        {today && !clockHidden && (
          <b className="lane-clock" style={{ left: gone }}>
            {clockIn(now, zone)}
          </b>
        )}
        {said && (
          <b className="lane-said" data-light="dawn" style={{ left: across(said.start) }}>
            {timeSpan(said.start, said.end, zone)}
          </b>
        )}
      </div>
      <div {...hand} className={cn("lane-track", onMake && "makes")} style={rows}>
        <span
          aria-hidden="true"
          className="lane-gone"
          data-whole={gone >= plan.width ? "" : undefined}
          style={{ width: gone }}
        />
        {hours.slice(1, -1).map((hour) => (
          <i
            key={hour}
            aria-hidden="true"
            className="lane-hour"
            style={{ left: (hour - from) * HOUR_PX }}
          />
        ))}
        {litLeaf && (
          <span
            aria-hidden="true"
            data-light="dawn"
            className="lane-lit"
            style={{ left: litLeaf.left, width: litLeaf.lasts }}
          />
        )}
        {shown && (
          <span
            aria-hidden="true"
            data-light="dawn"
            className="lane-slot"
            style={{
              left: across(shown.start),
              width: across(Math.min(shown.end, dayTo)) - across(shown.start),
            }}
          >
            <Icon name="plus" size="s" />
          </span>
        )}
        {today && <span aria-hidden="true" className="lane-now" style={{ left: gone }} />}
        <div className="lane-leaves">
          {plan.leaves.map((leaf) => (
            <MeetingLeaf
              key={leaf.m.id}
              m={leaf.m}
              place={leaf}
              world={world}
              onLit={(on) => setLit((was) => (on ? leaf.m.id : was === leaf.m.id ? null : was))}
            />
          ))}
        </div>
      </div>
    </section>
  );
}
