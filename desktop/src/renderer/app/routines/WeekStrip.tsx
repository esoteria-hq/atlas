// The week as one strip of time: days run left to right, now is a standing line, and every run
// stands on the rule at its hour, in its routine's ink. A run lights its card and a card its runs.
// Press a run for what it did or will do; pull one still to come and its routine moves with it.
import { useStore } from "@nanostores/react";
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  useRef,
  useState,
} from "react";
import { clockIn } from "../../lib/time";
import { type Cancel, nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { cap } from "../../lib/words";
import { Icon } from "../../components/icon";
import {
  BACK,
  type Clock,
  type Day,
  type Stood,
  daysAround,
  momentOn,
  placeOf,
  strikes,
} from "./runs-ahead";
import { dayClock, nextWhen, plainLine, runOutcome } from "./routine-words";
import { $ghost, $lit, $pull, clearedAsItGoes, useLit } from "./week-lit";
import "./week-strip.css";

/** A mark's sizes: the first at which the fullest hour still fits under the days' names. */
const SIZES = [22, 16, 10] as const;
const DOT = SIZES[2];
const GAP = 2;
/** A name beside a routine's first run to come: about a letter's width, and the most it takes. */
const LETTER_PX = 6.3;
const NAME_MOST = 118;
const NAME_LEAST = 76;
/** Every mark with its name if there is room, the names shorter, then none, then smaller marks. */
const TRIES: readonly (readonly [px: number, name: number])[] = [
  [SIZES[0], NAME_MOST],
  [SIZES[0], NAME_LEAST],
  [SIZES[1], NAME_LEAST],
  [SIZES[0], 0],
  [SIZES[1], 0],
  [DOT, 0],
];
/** Clear of now's line, on its own side of it. */
const NOW_CLEAR = 4;
/** The days' names over the runs, and the rule and its clocks under them. */
const NAMES_PX = 24;
const FOOT_PX = 31;
const BAR_PX = 5;
const SLOP_PX = 4;
const SNAP_MIN = 30;
/** A pull this near the strip's edge brings the next days in. */
const EDGE_PX = 48;
const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;

interface WeekHands {
  /** The clock to pull a run of `id` by; null for one that stays where it is. */
  clockOf: (id: string) => Clock | null;
  /** Where pulling `run` to `to` leaves its routine. */
  pulled: (run: Stood, clock: Clock, to: number) => Clock;
  /** The words for that schedule. */
  said: (clock: Clock) => string;
  /** Let go there. */
  drop: (run: Stood, clock: Clock) => void;
  /** Its note opens clear of the rule, `at` its mark down to the rule's own words. */
  open: (run: Stood, at: DOMRect) => void;
}

export function WeekStrip({
  stood,
  now,
  zone,
  openKey,
  hands,
}: {
  stood: readonly Stood[];
  now: number;
  zone: string | null | undefined;
  /** The run whose note is open. */
  openKey: string | null;
  hands: WeekHands;
}) {
  const days = daysAround(now, zone);
  const { dayPx, high, box, follow } = useStripSize(days.length);
  const lit = useLit();
  const ghost = useStore($ghost);
  const pull = useStore($pull);
  const [over, setOver] = useState<string | null>(null);
  const [stop, setStop] = useState<string | null>(null);

  /** Days along the strip, with the part of the day gone. */
  const along = (at: number): number | null => {
    const place = placeOf(at, days, zone);
    return place && place.index + place.minute / 1440;
  };
  // One switched on under the pointer has its real runs by now.
  const standing = stood.some((one) => one.of === ghost?.id && one.kind === "ahead");
  const ghosts: Stood[] =
    ghost && !standing
      ? strikes({ kind: "cron", cron: ghost.cron, zone }, now).map((one, i) => ({
          ...one,
          ...ghost,
          of: ghost.id,
          key: `${ghost.id} would ${i}`,
          kind: "ghost",
        }))
      : [];
  const all = [...stood, ...ghosts];
  const dayAt = along(now) ?? BACK;
  const { size, placed, bars } = stacked(all, along, dayPx, high, dayAt);
  const held = pull?.at === undefined ? null : nearest(placed, pull.id, pull.at);
  const lighting = pull?.id ?? lit;
  const read = held ?? (over ? placed.find((one) => one.run.key === over) : undefined);
  const busy = () => $pull.get()?.at !== undefined || box.current?.dataset.panning !== undefined;

  const ordered = [...bars, ...placed]
    .sort((a, b) => a.x - b.x)
    .filter((p) => p.run.kind !== "ghost");
  const first = ordered.find((one) => one.run.kind === "ahead") ?? ordered.at(-1);
  const current = ordered.some((one) => one.run.key === stop) ? stop : first?.run.key;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const at = ordered.findIndex((one) => one.run.key === current);
    const run = ordered[at]?.run;
    const to =
      event.key === "ArrowRight"
        ? ordered[at + 1]
        : event.key === "ArrowLeft"
          ? ordered[at - 1]
          : event.key === "Home"
            ? ordered[0]
            : event.key === "End"
              ? ordered.at(-1)
              : undefined;
    if (event.key === "ArrowDown" && run) {
      event.preventDefault();
      cardOf(run.of)?.querySelector<HTMLElement>("[data-roving]")?.focus();
      return;
    }
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    if (!to) return;
    setStop(to.run.key);
    markOf(box.current, to.run.key)?.focus();
  };

  const mark = ({ run, x, level }: Placed) => (
    <button
      key={run.key}
      type="button"
      data-raw="tile"
      data-run={run.key}
      data-run-of={run.of}
      data-kind={run.kind}
      data-light={run.kind === "waiting" || run.kind === "failed" ? "amber" : run.light}
      data-lit={lighting === run.of ? "" : undefined}
      data-held={held?.run.key === run.key ? "" : undefined}
      data-pulls={run.kind === "ahead" && hands.clockOf(run.of) ? "" : undefined}
      tabIndex={run.key === current ? 0 : -1}
      aria-label={saidRun(run, now, zone)}
      aria-expanded={openKey === run.key || undefined}
      aria-hidden={run.kind === "ghost" || undefined}
      className="strip-run"
      style={{ left: `calc(${x} * var(--day))`, bottom: `${level * (size + GAP)}px` }}
      onPointerDown={(event) => {
        const clock = run.kind === "ahead" ? hands.clockOf(run.of) : null;
        if (event.button === 0 && clock && box.current && !$pull.get()?.saving)
          pullRun(event, run, clock, box.current, { days, zone, now, dayPx }, hands);
      }}
      onPointerEnter={() => {
        if (busy()) return;
        setOver(run.key);
        $lit.set(run.of);
      }}
      onPointerLeave={() => {
        setOver((was) => (was === run.key ? null : was));
        if (!busy() && $lit.get() === run.of) $lit.set(null);
      }}
      onFocus={() => {
        setStop(run.key);
        setOver(run.key);
        $lit.set(run.of);
      }}
      onBlur={() => {
        setOver(null);
        if ($lit.get() === run.of) $lit.set(null);
      }}
      onClick={(event) => hands.open(run, reachOf(event.currentTarget))}
    >
      {size > DOT && <Icon name={run.icon} size="xs" solid />}
    </button>
  );

  const style: CSSProperties & Record<`--${string}`, string | number> = {
    "--days": days.length,
    "--mark": `${size}px`,
    "--bars": Math.max(0, ...bars.map((bar) => bar.level + 1)),
  };
  return (
    <section
      ref={clearedAsItGoes}
      aria-label="The week"
      data-week=""
      className="week-strip"
      data-pulling={held ? "" : undefined}
    >
      <div ref={follow} className="strip-box" onPointerDown={pan}>
        <div
          role="group"
          aria-label="Runs"
          className="strip-track"
          style={style}
          data-dots={size === DOT ? "" : undefined}
          data-lighting={lighting && all.some((one) => one.of === lighting) ? "" : undefined}
          onKeyDown={onKeyDown}
        >
          {days.map((day, i) => (
            <span
              key={day.start}
              aria-hidden="true"
              className={cn("strip-day", i < BACK && "gone")}
              data-today={i === BACK ? "" : undefined}
              style={{ left: `calc(${i} * var(--day))` }}
            >
              <b>{i === BACK ? "Today" : DAY_NAMES[day.weekday]}</b> {i !== BACK && day.date}
              <i />
              <i />
              <i />
            </span>
          ))}
          <span
            aria-hidden="true"
            className="strip-now"
            style={{ left: `calc(${dayAt} * var(--day))` }}
          />
          <div className="strip-runs">
            {placed.map(mark)}
            {placed.map(
              ({ run, x, level, name }) =>
                name !== undefined &&
                held?.run.key !== run.key && (
                  <span
                    key={run.of}
                    aria-hidden="true"
                    data-name={run.name}
                    className="strip-name"
                    data-lit={lighting === run.of ? "" : undefined}
                    style={{
                      left: `calc(${x} * var(--day) + ${size / 2 + 6}px)`,
                      bottom: `${level * (size + GAP)}px`,
                      width: `${name + 4}px`,
                    }}
                  />
                ),
            )}
            {bars.map(({ run, x, to, level }) => (
              <button
                key={run.key}
                type="button"
                data-raw="tile"
                data-run={run.key}
                data-run-of={run.of}
                data-kind={run.kind}
                data-light={run.light}
                data-lit={lighting === run.of ? "" : undefined}
                tabIndex={run.key === current ? 0 : -1}
                aria-label={saidRun(run, now, zone)}
                className="strip-bar"
                style={{
                  left: `calc(${x} * var(--day))`,
                  width: `calc(${to - x} * var(--day))`,
                  bottom: `calc(${-1 - level} * 5px)`,
                }}
                onPointerEnter={() => $lit.set(run.of)}
                onPointerLeave={() => $lit.get() === run.of && $lit.set(null)}
                onFocus={() => {
                  setStop(run.key);
                  $lit.set(run.of);
                }}
                onBlur={() => $lit.get() === run.of && $lit.set(null)}
                onClick={(event) => hands.open(run, reachOf(event.currentTarget))}
              />
            ))}
          </div>
          <div aria-hidden="true" className="strip-read">
            {read ? (
              <Reading key={`${read.x} ${read.run.key}`} x={read.x}>
                {held && pull ? (
                  <b>{hands.said(pull.clock)}</b>
                ) : (
                  <>
                    <b>{read.run.name}</b> {clockIn(read.run.at, zone)}
                  </>
                )}
              </Reading>
            ) : lighting ? (
              timesUnder(placed, lighting, dayPx).map((one) => (
                <span key={one.run.key} style={{ left: `calc(${one.x} * var(--day))` }}>
                  {clockIn(one.run.at, zone)}
                </span>
              ))
            ) : (
              <>
                <span style={{ left: `calc(${dayAt} * var(--day))` }}>
                  <b>{clockIn(now, zone)}</b>
                </span>
                {barNames(bars, dayAt).map((bar) => (
                  <span
                    key={bar.run.of}
                    data-start=""
                    style={{ left: `calc(${bar.x} * var(--day))` }}
                  >
                    {bar.run.name}
                  </span>
                ))}
              </>
            )}
          </div>
        </div>
      </div>
      <output className="sr-only">{held && pull ? hands.said(pull.clock) : ""}</output>
    </section>
  );
}

const markOf = (strip: HTMLElement | null, key: string) =>
  [...(strip?.querySelectorAll<HTMLElement>("[data-run]") ?? [])].find(
    (one) => one.dataset.run === key,
  );

function reachOf(mark: HTMLElement): DOMRect {
  const box = mark.getBoundingClientRect();
  const foot = mark.closest(".strip-track")?.getBoundingClientRect().bottom ?? box.bottom;
  return new DOMRect(box.x, box.y, box.width, Math.max(box.height, foot - box.y));
}

export const cardOf = (id: string) =>
  [...document.querySelectorAll<HTMLElement>("[data-of]")].find((one) => one.dataset.of === id);

/** Its time first, as the arrows go along the hours: "Mon 7 am, Pipeline check". */
function saidRun(run: Stood, now: number, zone: string | null | undefined): string {
  const at = new Date(run.at).toISOString();
  const until = run.to ? ` to ${clockIn(run.to, zone)}` : "";
  if (run.kind === "ahead" || run.kind === "ghost")
    return `${cap(nextWhen(at, new Date(now), zone))}${until}, ${run.name}`;
  const when = `${cap(dayClock(at, new Date(now), zone))}${until}, ${run.name}`;
  const did = run.run;
  if (!did) return `${when}: ${run.count} runs`;
  const words = did && (runOutcome(did) || (did.status !== "skipped" && did.output?.said));
  return `${when}: ${words ? plainLine(words) : "ran"}`;
}

/** Words under the rule at `x`, kept inside what is in view. */
function Reading({ x, children }: { x: number; children: ReactNode }) {
  const fit = (node: HTMLSpanElement | null) => {
    const seen = node?.closest(".strip-box")?.getBoundingClientRect();
    if (!node || !seen) return;
    const mine = node.getBoundingClientRect();
    const by = Math.max(0, seen.left + 12 - mine.left) - Math.max(0, mine.right - seen.right + 12);
    if (by) node.style.setProperty("--shift", `${by}px`);
  };
  return (
    <span ref={fit} style={{ left: `calc(${x} * var(--day))` }}>
      {children}
    </span>
  );
}

interface Placed {
  readonly run: Stood;
  /** Days along the strip. */
  readonly x: number;
  readonly to: number;
  readonly level: number;
  /** Room for its routine's name beside it, in pixels: its first run to come. */
  readonly name?: number;
}

/** Each run where it stands: on the rule, or on the one already there. Marks are as large as the
 * fullest hour allows, all of one size. */
export function stacked(
  runs: readonly Stood[],
  along: (at: number) => number | null,
  dayPx: number,
  high: number,
  nowAt = Number.NEGATIVE_INFINITY,
): { size: number; placed: readonly Placed[]; bars: readonly Placed[] } {
  const on = runs
    .flatMap((run) => {
      const x = along(run.at);
      return x === null ? [] : [{ run, x, to: (run.to && along(run.to)) || x }];
    })
    .sort((a, b) => a.x - b.x || a.run.key.localeCompare(b.run.key));
  const levels = <T extends { x: number; to: number }>(
    each: readonly T[],
    room: (one: T) => number,
  ) => {
    const ends: number[] = [];
    return each.map((one) => {
      const free = ends.findIndex((end) => one.x * dayPx >= end);
      const level = free < 0 ? ends.length : free;
      ends[level] = one.to * dayPx + room(one);
      return { ...one, level };
    });
  };
  const bars = levels(
    on.filter((one) => one.run.to),
    () => 2,
  );
  const under = Math.max(0, ...bars.map((bar) => bar.level + 1)) * BAR_PX;
  const named = new Set<string>();
  const firsts = new Set(
    on.flatMap(({ run }) => {
      if (run.to || run.kind !== "ahead" || named.has(run.of)) return [];
      named.add(run.of);
      return [run.key];
    }),
  );
  const at = (px: number, most: number) => {
    const clear = (px / 2 + NOW_CLEAR) / dayPx;
    const marks = on
      .filter((one) => !one.run.to)
      .map((one) => {
        const ahead = one.run.kind === "ahead" || one.run.kind === "ghost";
        const x = ahead ? Math.max(one.x, nowAt + clear) : Math.min(one.x, beforeNow(nowAt, clear));
        const words = Math.min(most, one.run.name.length * LETTER_PX);
        return { ...one, x, to: x, ...(most && firsts.has(one.run.key) ? { name: words } : {}) };
      })
      .sort((a, b) => a.x - b.x || a.run.key.localeCompare(b.run.key));
    const rows = Math.max(1, Math.floor((high - NAMES_PX - FOOT_PX - under + GAP) / (px + GAP)));
    const placed = levels(marks, ({ name }) => px + GAP + (name ? name + 10 : 0));
    return { size: px, rows, placed, fits: placed.every((one) => one.level < rows) };
  };
  let chosen = at(DOT, 0);
  for (const [px, most] of TRIES) {
    const one = at(px, most);
    if (!one.fits) continue;
    chosen = one;
    break;
  }
  // Past even that, the last ones share the top place.
  return {
    size: chosen.size,
    placed: chosen.placed.map((one) => ({ ...one, level: Math.min(one.level, chosen.rows - 1) })),
    bars,
  };
}

/** The last place before now, or anywhere when now isn't on the strip. */
const beforeNow = (nowAt: number, clear: number) =>
  Number.isFinite(nowAt) ? nowAt - clear : Number.POSITIVE_INFINITY;

/** Each all-day routine's name once, under the first whole day of it, no two under one day. */
function barNames(bars: readonly Placed[], nowAt: number): readonly Placed[] {
  const names: Placed[] = [];
  for (const bar of bars)
    if (
      bar.run.kind === "ahead" &&
      bar.x > nowAt + 0.4 &&
      !names.some((one) => one.run.of === bar.run.of || Math.abs(one.x - bar.x) < 0.9)
    )
      names.push(bar);
  return names;
}

function nearest(placed: readonly Placed[], id: string, at: number): Placed | undefined {
  let best: Placed | undefined;
  for (const one of placed)
    if (
      one.run.of === id &&
      one.run.kind === "ahead" &&
      (!best || Math.abs(one.run.at - at) < Math.abs(best.run.at - at))
    )
      best = one;
  return best;
}

/** The clocks under a lit routine's runs, none over the one before it. */
const CLOCK_PX = 50;
function timesUnder(placed: readonly Placed[], id: string, dayPx: number): readonly Placed[] {
  let clear = Number.NEGATIVE_INFINITY;
  return placed.filter((one) => {
    if (one.run.of !== id || one.x * dayPx < clear) return false;
    clear = one.x * dayPx + CLOCK_PX;
    return true;
  });
}

/** A day's width and the strip's height, followed from the box it stands in. It opens with
 * yesterday first: what ran before that is a pull away. */
function useStripSize(days: number) {
  const [size, setSize] = useState({ dayPx: 128, high: 180 });
  const box = useRef<HTMLDivElement | null>(null);
  const [follow] = useState(() => (view: HTMLDivElement | null) => {
    box.current = view;
    const on = view?.firstElementChild;
    if (!view || !on) return;
    let was = 0;
    const measure = () => {
      const { width, height } = on.getBoundingClientRect();
      const dayPx = width / days;
      if (!dayPx) return;
      if (dayPx !== was) view.scrollLeft = (was ? view.scrollLeft / was : BACK - 1) * dayPx;
      was = dayPx;
      setSize((had) =>
        had.dayPx === dayPx && had.high === height ? had : { dayPx, high: height },
      );
    };
    measure();
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    sized?.observe(view);
    return () => sized?.disconnect();
  });
  return { ...size, box, follow };
}

interface Ground {
  readonly days: readonly Day[];
  readonly zone: string | null | undefined;
  readonly now: number;
  readonly dayPx: number;
}

/** The half hour under `x` on the strip in `view`, never one already gone. */
function momentUnder(x: number, view: HTMLElement, { days, zone, now, dayPx }: Ground) {
  const track = view.firstElementChild?.getBoundingClientRect();
  if (!track) return null;
  const along = Math.max(0, (x - track.left) / dayPx);
  const index = Math.min(days.length - 1, Math.floor(along));
  const day = days[index];
  if (!day) return null;
  const steps = 1440 / SNAP_MIN;
  const step = Math.min(steps - 1, Math.round((along - index) * steps));
  const at = momentOn(day, step * SNAP_MIN, zone);
  const half = SNAP_MIN * 60_000;
  return at > now ? at : (Math.floor(now / half) + 1) * half;
}

/** Listens to the window for one press, from the hand's going down to its coming up. */
function whileDown(on: {
  move: (event: PointerEvent) => void;
  /** Let go; `kept` is false when the press was taken away or Escape ended it. */
  end: (kept: boolean) => void;
}) {
  const stop = new AbortController();
  const done = (kept: boolean) => {
    stop.abort();
    on.end(kept);
  };
  const { signal } = stop;
  window.addEventListener("pointermove", on.move, { signal });
  window.addEventListener("pointerup", () => done(true), { signal });
  window.addEventListener("pointercancel", () => done(false), { signal });
  window.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      done(false);
    },
    { signal, capture: true },
  );
}

/** The press that ends a pull opens nothing, nor does letting go after Escape. */
function swallowClick(up: boolean) {
  if (!up) {
    window.addEventListener("pointerup", () => swallowClick(true), { once: true });
    return;
  }
  const stop = new AbortController();
  const swallow = (event: MouseEvent) => {
    event.stopPropagation();
    event.preventDefault();
    stop.abort();
  };
  window.addEventListener("click", swallow, { capture: true, signal: stop.signal });
  nextFrame(() => stop.abort());
}

/** Pulls `run` along the strip until it is let go: its whole routine moves with it. */
function pullRun(
  event: ReactPointerEvent<HTMLElement>,
  run: Stood,
  clock: Clock,
  view: HTMLElement,
  ground: Ground,
  hands: WeekHands,
) {
  const mine = event.currentTarget.getBoundingClientRect();
  const from = event.clientX;
  const by = from - (mine.left + mine.width / 2);
  let x = from;
  let edges: Cancel | null = null;
  const pull = () => {
    const at = momentUnder(x - by, view, ground);
    const was = $pull.get();
    if (at === null || (was?.id === run.of && was.at === at)) return;
    $pull.set({ id: run.of, clock: hands.pulled(run, clock, at), at });
  };
  const edge = () => {
    const seen = view.getBoundingClientRect();
    const by = x > seen.right - EDGE_PX ? 5 : x < seen.left + EDGE_PX ? -5 : 0;
    if (by) {
      view.scrollLeft += by;
      pull();
    }
    edges = nextFrame(edge);
  };
  whileDown({
    move: (moved) => {
      x = moved.clientX;
      if (!edges) {
        if (Math.abs(x - from) < SLOP_PX) return;
        $lit.set(run.of);
        edges = nextFrame(edge);
      }
      pull();
    },
    end: (kept) => {
      if (!edges) return;
      edges();
      swallowClick(kept);
      $lit.set(null);
      const pulled = $pull.get();
      if (!kept || !pulled || JSON.stringify(pulled.clock) === JSON.stringify(clock))
        return $pull.set(null);
      hands.drop(run, pulled.clock);
    },
  });
}

/** Pulls the strip itself, to the days before and after. */
function pan(event: ReactPointerEvent<HTMLElement>) {
  const on = event.target instanceof Element ? event.target.closest("[data-run]") : null;
  if (event.button !== 0 || event.pointerType !== "mouse" || on) return;
  const view = event.currentTarget;
  const from = event.clientX + view.scrollLeft;
  view.dataset.panning = "";
  whileDown({
    move: (moved) => {
      view.scrollLeft = from - moved.clientX;
    },
    end: () => {
      delete view.dataset.panning;
    },
  });
}
