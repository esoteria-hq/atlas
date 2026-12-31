// The day a meeting would land in, drawn to scale: what is already on it in halftone, this meeting
// in ink, so a clash or a full afternoon is seen before "Your day" is opened to read it. While the
// card waits the meeting is picked up and slid to another hour, or its end pulled, on the strip
// itself (`onSlide`): it stays under the hand, its times step by a quarter, and let go it settles.
import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react";
import { clockWords } from "../../../shared/clock-words";
import { minutesOn } from "../../lib/day-clock";
import { usePutBack } from "../../lib/use-put-back";
import { cn } from "../../lib/utils";

interface StripEvent {
  start: string;
  end: string;
  mine: boolean;
  title?: string | undefined;
}

/** Hours into a day, from and to. */
export interface Slot {
  from: number;
  to: number;
}

const OPENS = 8;
const CLOSES = 18;
/** Slid, a meeting may want an earlier or a later hour than a day's usual ones. */
const SLIDES_FROM = 7;
const SLIDES_TO = 20;
const STEP = 0.25;

/** Hours into the day in `zone`, 9.5 for half past nine; null for a time that can't be read. */
export function hourIn(moment: string, zone: string): number | null {
  const at = Date.parse(moment);
  return Number.isNaN(at) ? null : minutesOn(at, zone) / 60;
}

export function slotIn(start: string, end: string, zone: string): Slot | null {
  const from = hourIn(start, zone);
  const until = hourIn(end, zone);
  if (from === null || until === null) return null;
  // One that ends after midnight runs off the strip's end.
  return { from, to: until > from ? until : 24 };
}

const sameSlot = (one: Slot | null, other: Slot | null): boolean =>
  one?.from === other?.from && one?.to === other?.to;

const hourWords = (hour: number): string => {
  const minutes = Math.round(hour * 60) % 1440;
  return clockWords(Math.floor(minutes / 60), minutes % 60);
};

const stepped = (hour: number) => Math.round(hour / STEP) * STEP;
const within = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

const BLOCKS = {
  mine: "inset-y-1 z-1 bg-ink ring-1 ring-paper",
  left: "inset-y-1 border border-dashed border-ink-4",
  other:
    "inset-y-1 bg-paper-3 bg-[radial-gradient(circle,var(--color-ink-4)_0.8px,transparent_1.1px)] bg-size-[4px_4px] ring-1 ring-paper",
  /** The meeting stands on it. */
  over: "inset-y-1 bg-paper-3 bg-[radial-gradient(circle,var(--color-ink)_1.1px,transparent_1.4px)] bg-size-[4px_4px] ring-1 ring-ink-3",
} as const;

interface Hold {
  kind: "move" | "stretch";
  /** Where the hand took hold, and what of the meeting was there. */
  x: number;
  was: Slot;
  /** Under the hand, between the steps. */
  now: Slot;
  opens: number;
  closes: number;
}

export function DayStrip({
  events,
  left = null,
  zone,
  onSlide,
}: {
  events: readonly StripEvent[];
  /** The time a moved meeting leaves, drawn as its empty outline. */
  left?: Pick<StripEvent, "start" | "end"> | null | undefined;
  zone: string;
  /** Takes the meeting's new hours, each time they step to another quarter. */
  onSlide?: ((slot: Slot) => void) | undefined;
}) {
  const track = useRef<HTMLSpanElement>(null);
  const [hold, setHold] = useState<Hold | null>(null);
  const drawn = events.flatMap((event) => {
    const slot = slotIn(event.start, event.end, zone);
    return slot ? [{ ...event, ...slot }] : [];
  });
  const leaves = left ? slotIn(left.start, left.end, zone) : null;
  const mine = drawn.find((event) => event.mine);
  const back = usePutBack<Slot | null>({
    now: mine ? { from: mine.from, to: mine.to } : null,
    put: (was) => {
      setHold(null);
      if (was) onSlide?.(was);
    },
    same: sameSlot,
  });
  if (!mine) return null;
  const all = [...drawn, ...(leaves ? [leaves] : [])];
  const opens =
    hold?.opens ??
    Math.min(onSlide ? SLIDES_FROM : OPENS, ...all.map((event) => Math.floor(event.from)));
  const closes =
    hold?.closes ??
    Math.max(onSlide ? SLIDES_TO : CLOSES, ...all.map((event) => Math.ceil(event.to)));
  const share = (hour: number) => (hour - opens) / (closes - opens);
  const along = (hour: number) => `${share(hour) * 100}%`;
  const place = ({ from, to }: Slot) => ({ left: along(from), right: `calc(100% - ${along(to)})` });
  const marks: number[] = [];
  for (let hour = Math.ceil(opens / 3) * 3; hour < closes; hour += 3)
    if (hour > opens) marks.push(hour);

  const slide = (next: Slot) => {
    if (next.from !== mine.from || next.to !== mine.to) onSlide?.(next);
  };
  const hourAt = (x: number) => {
    const box = track.current?.getBoundingClientRect();
    return box?.width ? opens + ((x - box.left) / box.width) * (closes - opens) : opens;
  };
  const take = (event: PointerEvent<HTMLElement>, kind: Hold["kind"], was: Slot = mine) => {
    if (!onSlide || event.button !== 0) return;
    event.stopPropagation();
    track.current?.setPointerCapture?.(event.pointerId);
    setHold({ kind, x: event.clientX, was, now: was, opens, closes });
  };
  const onDown = (event: PointerEvent<HTMLElement>) => {
    if (!onSlide || event.button !== 0) return;
    back.takeUp();
    // A press on an open hour brings the meeting there, already in the hand.
    const long = mine.to - mine.from;
    const from = within(stepped(hourAt(event.clientX) - long / 2), opens, closes - long);
    const there = { from, to: from + long };
    slide(there);
    take(event, "move", there);
  };
  const onMove = (event: PointerEvent<HTMLElement>) => {
    const width = track.current?.getBoundingClientRect().width;
    if (!hold || !width) return;
    const by = ((event.clientX - hold.x) / width) * (closes - opens);
    const { was } = hold;
    if (hold.kind === "stretch") {
      const to = within(was.to + by, was.from + STEP, closes);
      setHold({ ...hold, now: { from: was.from, to } });
      return slide({ from: was.from, to: within(stepped(to), was.from + STEP, closes) });
    }
    const long = was.to - was.from;
    const from = within(was.from + by, opens, closes - long);
    setHold({ ...hold, now: { from, to: from + long } });
    const at = within(stepped(from), opens, closes - long);
    slide({ from: at, to: at + long });
  };
  const letGo = () => setHold(null);
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (back.onEscape(event)) return;
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!by || event.metaKey || event.ctrlKey || event.altKey) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.shiftKey)
      return slide({
        from: mine.from,
        to: within(stepped(mine.to + by * STEP), mine.from + STEP, 24),
      });
    const long = mine.to - mine.from;
    // The next quarter that way, so one that starts at ten past steps on to a quarter.
    const next = by > 0 ? Math.floor(mine.from / STEP) + 1 : Math.ceil(mine.from / STEP) - 1;
    const from = within(next * STEP, 0, 24 - long);
    slide({ from, to: from + long });
  };

  const shown = hold?.now ?? mine;
  const said = `${hourWords(mine.from)} to ${hourWords(mine.to)}`;
  const middle = share((shown.from + shown.to) / 2);
  return (
    <span data-day-strip="" className="block w-full max-w-[520px] select-none">
      <span
        ref={track}
        aria-hidden={onSlide ? undefined : "true"}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={letGo}
        onPointerCancel={letGo}
        className={cn(
          "relative block rounded-[6px] bg-paper",
          onSlide ? "h-9 cursor-copy touch-none" : "h-7 overflow-hidden",
        )}
      >
        {marks.map((hour) => (
          <i
            key={hour}
            className="absolute inset-y-0 w-px bg-hair-2"
            style={{ left: along(hour) }}
          />
        ))}
        {leaves && (
          <i className={cn("absolute rounded-[4px]", BLOCKS.left)} style={place(leaves)} />
        )}
        {drawn
          .filter((event) => !event.mine)
          .map((event, index) => (
            <i
              key={index}
              title={
                event.title && `${event.title}, ${hourWords(event.from)} to ${hourWords(event.to)}`
              }
              className={cn(
                "absolute rounded-[4px]",
                event.from < mine.to && event.to > mine.from ? BLOCKS.over : BLOCKS.other,
              )}
              style={place(event)}
            />
          ))}
        {onSlide ? (
          <span
            role="slider"
            tabIndex={0}
            aria-label="When it is"
            aria-valuemin={0}
            aria-valuemax={1440}
            aria-valuenow={Math.round(mine.from * 60)}
            aria-valuetext={said}
            title="Slide it to another time"
            onFocus={back.onFocus}
            onPointerDown={(event) => {
              back.takeUp();
              take(event, "move");
            }}
            onKeyDown={onKeyDown}
            className={cn(
              "group/slot absolute inset-y-1 z-2 min-w-2.5 rounded-[4px] bg-ink ring-1 ring-paper outline-offset-2 before:absolute before:-inset-x-1.5 before:-inset-y-1 focus-visible:outline-2 focus-visible:outline-ink",
              hold
                ? "cursor-grabbing shadow-(--shadow-raise)"
                : "cursor-grab transition-[left,right,box-shadow] duration-200 ease-paper hover:shadow-(--shadow-raise) motion-reduce:transition-none",
            )}
            style={place(shown)}
          >
            <span
              aria-hidden="true"
              data-slot-end=""
              title="Pull its end"
              onPointerDown={(event) => {
                back.takeUp();
                take(event, "stretch");
              }}
              className="absolute inset-y-0 -right-2 grid w-3.5 cursor-ew-resize place-items-center"
            >
              <i className="h-3 w-[3px] rounded-full bg-ink opacity-0 ring-2 ring-paper transition-opacity duration-150 group-hover/slot:opacity-100 group-focus-visible/slot:opacity-100" />
            </span>
          </span>
        ) : (
          <i className={cn("absolute rounded-[4px]", BLOCKS.mine)} style={place(mine)} />
        )}
      </span>
      <span
        aria-hidden="true"
        className="relative mt-1 block h-3.5 text-[10px] leading-[14px] text-ink-3"
      >
        {marks.map((hour) => (
          <span
            key={hour}
            className={cn(
              "absolute -translate-x-1/2 whitespace-nowrap transition-opacity duration-150",
              onSlide && Math.abs(share(hour) - middle) < 0.13 && "opacity-0",
            )}
            style={{ left: along(hour) }}
          >
            {clockWords(hour, 0)}
          </span>
        ))}
        {onSlide && (
          <span
            data-slot-time=""
            className={cn(
              "absolute -translate-x-1/2 font-medium whitespace-nowrap text-ink",
              !hold && "transition-[left] duration-200 ease-paper motion-reduce:transition-none",
            )}
            style={{ left: `${within(middle, 0.04, 0.96) * 100}%` }}
          >
            {hourWords(mine.from)}
          </span>
        )}
      </span>
    </span>
  );
}
