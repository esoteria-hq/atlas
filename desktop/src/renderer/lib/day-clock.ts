// Reading and setting the clock of a zone: the user's own (`useRepZone`), which every page's times
// are on, not the computer's. All of it goes through one reader here; `time.ts` puts it in words.
// A day is a plain `Date` at its midnight, only its year, month and day meant; an instant is in
// milliseconds.
import { clockWords } from "../../shared/clock-words";

/** An IANA name; none, or one no one knows, is this computer's clock. */
export type Zone = string | null | undefined;

interface Wall {
  y: number;
  mo: number;
  d: number;
  /** Minutes since its midnight. */
  at: number;
}

const formats = new Map<string, Intl.DateTimeFormat | null>();

/** Made once for a zone: a month lays out hundreds of times. Null for one no one knows. */
function formatOf(zone: string): Intl.DateTimeFormat | null {
  const made = formats.get(zone);
  if (made !== undefined) return made;
  let format: Intl.DateTimeFormat | null;
  try {
    format = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      hourCycle: "h23",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "numeric",
      minute: "numeric",
    });
  } catch {
    format = null;
  }
  formats.set(zone, format);
  return format;
}

/** `zone`, where this computer knows it. */
export const knownZone = (zone: Zone): string | undefined =>
  zone && formatOf(zone) ? zone : undefined;

/** What a clock and a calendar on the wall there say. */
function wallOf(t: number, zone?: Zone): Wall {
  const format = zone ? formatOf(zone) : null;
  if (!format || !Number.isFinite(t)) {
    const at = new Date(t);
    return {
      y: at.getFullYear(),
      mo: at.getMonth(),
      d: at.getDate(),
      at: at.getHours() * 60 + at.getMinutes(),
    };
  }
  const said: Record<string, number> = {};
  for (const { type, value } of format.formatToParts(t)) said[type] = Number(value);
  const { year = 0, month = 1, day = 1, hour = 0, minute = 0 } = said;
  return { y: year, mo: month - 1, d: day, at: hour * 60 + minute };
}

/** The day an instant falls on. */
export function dayOf(t: number, zone?: Zone): Date {
  const { y, mo, d } = wallOf(t, zone);
  return new Date(y, mo, d);
}

/** Minutes past midnight an instant is. */
export const minutesOn = (t: number, zone?: Zone): number => wallOf(t, zone).at;

/** When a day's clock says `minutes` past its midnight; a time the clocks skip is the next one. */
export function instantOf(day: Date, minutes: number, zone?: Zone): number {
  const [y, mo, d] = [day.getFullYear(), day.getMonth(), day.getDate()];
  if (!zone || !formatOf(zone)) return new Date(y, mo, d, 0, minutes).getTime();
  const want = Date.UTC(y, mo, d, 0, minutes);
  const behind = (t: number) => {
    const wall = wallOf(t, zone);
    return want - Date.UTC(wall.y, wall.mo, wall.d, 0, wall.at);
  };
  const near = want + behind(want);
  const at = near + behind(near);
  return behind(at) > 0 ? at + behind(at) : at;
}

const starts = new Map<string, number>();
/** When a day begins. */
export function dayStart(day: Date, zone?: Zone): number {
  if (!zone) return new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
  const key = `${zone} ${day.getFullYear()}-${day.getMonth()}-${day.getDate()}`;
  const known = starts.get(key);
  if (known !== undefined) return known;
  const at = instantOf(day, 0, zone);
  starts.set(key, at);
  return at;
}

/** A time of day as every screen says it: "4 pm", "2:30 pm". */
export function clockIn(t: number | Date, zone?: Zone): string {
  const at = minutesOn(Number(t), zone);
  return clockWords(Math.floor(at / 60), at % 60);
}

/** "4 to 4:30 pm", "11:30 am to 1 pm": the half of the day once when both ends share it. */
export function spanIn(start: number, end: number, zone?: Zone): string {
  const from = clockIn(start, zone);
  const to = clockIn(end, zone);
  const half = / (?:am|pm)$/.exec(to)?.[0];
  return `${half && from.endsWith(half) ? from.slice(0, -half.length) : from} to ${to}`;
}

const two = (n: number) => String(n).padStart(2, "0");
/** "2026-10-09T14:30": what a form's day and time fields keep. */
export function wallText(t: number, zone?: Zone): string {
  const { y, mo, d, at } = wallOf(t, zone);
  return `${y}-${two(mo + 1)}-${two(d)}T${two(Math.floor(at / 60))}:${two(at % 60)}`;
}

/** Noon of a day given as "2026-10-09": where a thing with a day and no time stands. */
export const noonOf = (key: string, zone?: Zone): number =>
  instantFrom(`${key.slice(0, 10)}T12:00`, zone);

/** The instant such a text says; NaN for none. */
export function instantFrom(text: string, zone?: Zone): number {
  const said = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(text);
  if (!said) return Number.NaN;
  const [y = 0, mo = 1, d = 1, h = 0, m = 0] = said.slice(1).map(Number);
  return instantOf(new Date(y, mo - 1, d), h * 60 + m, zone);
}
