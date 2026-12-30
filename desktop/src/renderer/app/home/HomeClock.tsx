// Home's clock, the one large figure in the app. Its digits or the rule under them pulled left or
// right, it runs the day back and on, Atlas going over with it as the sun: the line above says what
// the user has or had at that hour, and its leaf rises in the row below. Let go, the clock and the
// row both come back. Its words are the greeting's; a screen reader hears the greeting.
import {
  type PointerEvent as ReactPointerEvent,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { useStore } from "@nanostores/react";
import type { CalendarMeeting } from "../../api/meetings";
import { useRepZone } from "../../api/settings";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useClockHour } from "../../store/hour-off";
import { $lifted, $marked, $scrubbing, $things, hourOn, thingAt } from "../../store/home-day";

/** How far the pointer goes for an hour. */
const HOUR_PX = 26;
const BACK_MS = 700;
const SNAP = 12; // twelfths of an hour: five minutes

interface ClockWords {
  day: string;
  clock: string;
  half: string;
  rest: string;
}

/** The hour a clock face says, 0 to 24: "6:42" and "am", or "12" and "am". */
export function hourOf({ clock, half }: Pick<ClockWords, "clock" | "half">): number {
  const [hour = 0, minute = 0] = clock.split(":").map(Number);
  const past = half.trim() === "pm" ? 12 : 0;
  return (hour % 12) + past + minute / 60;
}

/** What the face says at `hour`, to five minutes. */
export function faceAt(hour: number): Pick<ClockWords, "clock" | "half"> {
  const minutes = Math.round((((hour % 24) + 24) % 24) * SNAP) * (60 / SNAP);
  const at = Math.floor(minutes / 60) % 24;
  const past = String(minutes % 60).padStart(2, "0");
  return { clock: `${at % 12 || 12}:${past}`, half: at < 12 ? "am" : "pm" };
}

/** What the hand has hold of, where it took it, and how far the clock was pulled by then. */
interface Held {
  readonly by: "digits" | "rule";
  readonly x: number;
  readonly from: number;
}

/** The hour on the rule under the pointer. */
function hourUnder(event: ReactPointerEvent<HTMLElement>): number {
  const box = event.currentTarget.getBoundingClientRect();
  return box.width > 0 ? ((event.clientX - box.left) / box.width) * 24 : 0;
}

/** How long the clock stays at an hour that was pressed. */
const STAYS_MS = 2_600;
/** Less than this and it was a press, not a pull. */
const SLOP_PX = 3;

export function HomeClock({
  words,
  small,
  meetings,
}: {
  words: ClockWords;
  small: boolean;
  /** The user's meetings still to come today. */
  meetings: readonly CalendarMeeting[];
}) {
  const now = hourOf(words);
  const zone = useRepZone();
  const [pulled, setPulled] = useState<number | null>(null);
  const held = useRef<Held | null>(null);
  const whole = useRef<HTMLSpanElement>(null);
  const back = useRef<Cancel | null>(null);
  const things = useStore($things);
  const marked = useStore($marked);
  useClockHour(now, pulled ?? 0);

  const pull = (to: number) => {
    const by = Math.min(24 - now, Math.max(-now, to));
    if (!$scrubbing.get()) {
      holdColon(whole.current);
      $scrubbing.set(true);
      window.addEventListener("keydown", letGo.current, true);
    }
    setPulled(by);
    $lifted.set(thingAt(now + by, things));
  };
  const take = (event: ReactPointerEvent<HTMLElement>, by: Held["by"]) => {
    if (event.button !== 0) return;
    back.current?.();
    held.current = { by, x: event.clientX, from: pulled ?? 0 };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };
  const move = (event: ReactPointerEvent<HTMLElement>) => {
    const { current } = held;
    if (!current) return;
    const by = event.clientX - current.x;
    if (!$scrubbing.get() && Math.abs(by) < SLOP_PX) return;
    // The digits turn by the hand; the rule's handle stays under it.
    pull(current.by === "rule" ? hourUnder(event) - now : current.from + by / HOUR_PX);
  };
  /** Pressed at an hour and let go, the clock stays there long enough to be read. */
  const release = (event: ReactPointerEvent<HTMLElement>) => {
    const was = held.current;
    if (!was || was.by === "digits" || Math.abs(event.clientX - was.x) > SLOP_PX) return up();
    held.current = null;
    back.current?.();
    back.current = after(STAYS_MS, up);
  };
  const up = () => {
    held.current = null;
    if (!$scrubbing.get()) return;
    window.removeEventListener("keydown", letGo.current, true);
    $lifted.set(null);
    $scrubbing.set(false);
    const start = performance.now();
    const at = pulled ?? 0;
    const step = () => {
      const t = prefersReducedMotion() ? 1 : Math.min(1, (performance.now() - start) / BACK_MS);
      setPulled(t < 1 ? at * (1 - t) ** 3 : null);
      back.current = t < 1 ? nextFrame(step) : null;
    };
    step();
  };
  // Escape lets go of it wherever it was pulled to.
  const letGo = useRef((event: KeyboardEvent) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    putDown.current();
  });
  const putDown = useRef(up);
  useImperativeHandle(putDown, () => up);

  const hour = now + (pulled ?? 0);
  const { clock, half } = pulled === null ? words : faceAt(hour);
  const [hours = "", minutes = "00"] = clock.split(":");
  const spans = meetings.map((m) => {
    const start = hourOn(m.start, zone);
    return { id: m.id, title: m.title || "A meeting", start, end: start + lengthOf(m) };
  });
  const at = pulled === null ? null : thingAt(hour, things);
  const line =
    pulled === null
      ? words.day
      : ((at && things[at]?.title) ?? (hour < now ? "Nothing then" : "Free"));
  return (
    <span ref={whole} className={cn("home-clock", small && "home-clock-small")}>
      <span data-day="">{line}</span>{" "}
      <span
        data-clock=""
        data-pulled={pulled === null ? undefined : ""}
        className="cursor-ew-resize touch-none select-none"
        onPointerDown={(event) => take(event, "digits")}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
      >
        <span data-hours="">{hours}</span>
        <span data-colon="">:</span>
        <span data-minutes="">
          {[...minutes].map((digit, i) => (
            <span key={i}>{digit}</span>
          ))}
        </span>
      </span>{" "}
      <span data-half="">{half.trim()}</span>
      <span className="sr-only"> · </span>
      <DayRule
        hour={hour}
        now={now}
        meetings={spans}
        marked={marked}
        onTake={(event) => {
          take(event, "rule");
          if (event.button === 0) pull(hourUnder(event) - now);
        }}
        onMove={move}
        onUp={release}
      />
      <span className="sr-only">{words.rest}</span>
    </span>
  );
}

/** While it is pulled the colon stands still and the digits turn round it: where it stands now is
 * kept for the face to be set by. */
function holdColon(face: HTMLElement | null): void {
  const colon = face?.querySelector("[data-colon]");
  if (!face || !colon) return;
  const at = colon.getBoundingClientRect().left - face.getBoundingClientRect().left;
  face.style.setProperty("--colon-at", `${Math.round(at)}px`);
}

const lengthOf = (m: CalendarMeeting): number =>
  Math.max(0.25, (new Date(m.end).getTime() - new Date(m.start).getTime()) / 3_600_000);

const HOURS = Array.from({ length: 25 }, (_, hour) => hour);
const along = (hour: number) => `${(Math.min(24, Math.max(0, hour)) / 24) * 100}%`;

/** The day as a rule under the clock, midnight to midnight: a mark an hour, each meeting a bar, now
 * and where the clock has been pulled. Its handle is taken hold of, or it is pressed at an hour. */
function DayRule({
  hour,
  now,
  meetings,
  marked,
  onTake,
  onMove,
  onUp,
}: {
  hour: number;
  now: number;
  meetings: readonly { id: string; start: number; end: number }[];
  /** The leaf under the hand, or the one the clock is pulled to. */
  marked: string | null;
  onTake: (event: ReactPointerEvent<HTMLElement>) => void;
  onMove: (event: ReactPointerEvent<HTMLElement>) => void;
  onUp: (event: ReactPointerEvent<HTMLElement>) => void;
}) {
  const things = useStore($things);
  return (
    <span
      aria-hidden="true"
      data-day-rule=""
      className="touch-none select-none"
      onPointerDown={onTake}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={onUp}
    >
      {HOURS.map((mark) => (
        <i key={mark} data-long={mark % 6 === 0 ? "" : undefined} style={{ left: along(mark) }} />
      ))}
      {meetings.map((m) => (
        <b key={m.id} style={{ left: along(m.start), width: along(m.end - m.start) }} />
      ))}
      {Object.entries(things).map(
        ([key, thing]) =>
          thing && (
            <s
              key={key}
              data-light={thing.light}
              data-marked={key === marked ? "" : undefined}
              style={{ left: along(thing.hour) }}
            />
          ),
      )}
      <em data-now="" style={{ left: along(now) }} />
      <em data-handle="" style={{ left: along(hour) }} />
    </span>
  );
}
