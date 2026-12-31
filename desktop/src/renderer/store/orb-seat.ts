// Which box Atlas's orb belongs in. There is one orb, drawn once by the shell; each box the user
// talks to Atlas in has a seat for it, and the box they last came to has the orb. With no box open
// Atlas is the sun over the page, or stands where the user set them down. How it gets there is
// components/orb/orb-air.ts.
import { atom } from "nanostores";

/** `sun`: up in the sky, where Atlas is with no box open. `perch`: where the user set them down.
 * `box`: a box on the page. `find`: the field of Search or ask. Each gives way to the next. */
export type SeatKind = "sun" | "perch" | "box" | "find";

const RANK: Readonly<Record<SeatKind, number>> = { sun: 0, perch: 1, box: 2, find: 3 };

const seats: HTMLElement[] = [];
const moved = new Set<() => void>();

/** The kind of seat the orb belongs in now. */
export const $seated = atom<SeatKind | null>(null);

/** What the microphone hears for the box the orb is in, 0 to 1; null when nobody is talking. */
export const $hearing = atom<number | null>(null);

const isKind = (kind: string | undefined): kind is SeatKind => kind !== undefined && kind in RANK;
const kindOf = (seat: HTMLElement): SeatKind =>
  isKind(seat.dataset.orbSeat) ? seat.dataset.orbSeat : "box";

function changed(): void {
  const now = seats.at(-1);
  $seated.set(now ? kindOf(now) : null);
  for (const run of moved) run();
}

export function takeSeat(seat: HTMLElement): () => void {
  const rank = RANK[kindOf(seat)];
  const over = seats.findIndex((one) => RANK[kindOf(one)] > rank);
  seats.splice(over < 0 ? seats.length : over, 0, seat);
  changed();
  return () => {
    seats.splice(seats.indexOf(seat), 1);
    changed();
  };
}

export const seatNow = (): HTMLElement | undefined => seats.at(-1);

export const allSeats = (): readonly HTMLElement[] => seats;

/** Calls `run` whenever a seat comes, goes, or takes the orb. */
export function onSeats(run: () => void): () => void {
  moved.add(run);
  return () => void moved.delete(run);
}

/** The box a seat is in: what the user types in, with its keys. */
export const boxOf = (seat: HTMLElement): Element | null =>
  seat.closest("form, [data-orb-box]") ?? seat.parentElement;

/** The user went into a box on the page (of two side by side): the orb comes to it. */
export function comeTo(target: Node): void {
  const now = seatNow();
  if (now && (kindOf(now) === "find" || boxOf(now)?.contains(target))) return;
  const next = seats.find((seat) => kindOf(seat) === "box" && boxOf(seat)?.contains(target));
  if (!next) return;
  seats.splice(seats.indexOf(next), 1);
  seats.push(next);
  changed();
}
