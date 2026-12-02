// After the user's Dismiss on a card of Atlas's own work, its place asks why for a few seconds:
// Not useful, Already handled, Wrong time, Stop bringing these (ESO-156). The one owner of the card
// asked about now: one at a time, a second Dismiss replacing the first with no reason. The card is
// kept as the list drew it at the press (`place`), so Needs you and Home put the reasons where it
// stood (`api/needs.ts` `useNeeds().shown`, `store/found-today.ts`) while every count leaves it
// out. Pressing nothing dismisses exactly as before: the reason is optional and never blocks.
import { atom } from "nanostores";
import type { CardDismissReason, DismissedCardKind, ExecutionCard } from "../../contract/generated";
import type { Need } from "../api/needs";
import { oneTimer } from "../lib/timers";

/** How long the reasons stand while the user presses none. */
export const REASONS_MS = 8_000;
/** How long the row thanks the user for a reason before it goes. */
export const THANKS_MS = 1_500;

/** Where the dismissed card was drawn: a Needs you or Home ask, a Finding on Home's Today, or
 * work a notice opened on Needs you. */
export type ReasonPlace =
  | { list: "needs"; need: Need }
  | { list: "found"; work: ExecutionCard }
  | { list: "opened"; work: ExecutionCard };

export interface Asking {
  /** The dismissed cards as `trail.dismiss_reason` names them: one, or a card group's. */
  card: DismissedCardKind;
  ids: readonly string[];
  /** Its heading, for the row's accessible name. */
  heading: string;
  place: ReasonPlace;
  /** The reason the engine kept: the row thanks, then goes. Null while it asks. */
  given: CardDismissReason | null;
}

export const $whyDismissed = atom<Asking | null>(null);

const timer = oneTimer();
let endsAt = 0;
let leftWhenHeld = 0;

function standFor(ms: number): void {
  endsAt = Date.now() + ms;
  timer.start(ms, endWhy);
}

/** The user dismissed this card of Atlas's own work here: its place asks why. */
export function askWhy(asked: Omit<Asking, "given">): void {
  leftWhenHeld = 0;
  $whyDismissed.set({ ...asked, given: null });
  standFor(REASONS_MS);
}

/** The pointer is on the row (true) or left it (false): the countdown waits, then goes
 * on with what it had left, so a reason is never taken away mid-aim. */
export function holdWhy(held: boolean): void {
  const asked = $whyDismissed.get();
  if (!asked || asked.given) return;
  if (held && timer.armed()) {
    leftWhenHeld = Math.max(0, endsAt - Date.now());
    timer.cancel();
  } else if (!held && !timer.armed()) standFor(leftWhenHeld || REASONS_MS);
}

/** The engine kept `reason` for `about`: its row thanks the user, then goes. An answer that comes
 * after the user dismissed another card leaves that card's row asking. */
export function whyGiven(about: Pick<Asking, "card" | "ids">, reason: CardDismissReason): void {
  const asked = $whyDismissed.get();
  if (!asked || asked.card !== about.card || asked.ids.join() !== about.ids.join()) return;
  $whyDismissed.set({ ...asked, given: reason });
  standFor(THANKS_MS);
}

/** The row goes now: its time is up, Escape, or the Dismiss turned out refused. */
export function endWhy(): void {
  timer.cancel();
  $whyDismissed.set(null);
}

/** Whether `asked` is about the card drawn at `place`. */
export function asksAt(asked: Asking | null, place: ReasonPlace): boolean {
  if (!asked) return false;
  const at = asked.place;
  if (at.list === "needs") return place.list === "needs" && at.need.key === place.need.key;
  return place.list === at.list && at.work.id === place.work.id;
}

/** The Need kept in its place while asked, for `needsOf`; null otherwise. */
export const leavingNeed = (asked: Asking | null): Need | null =>
  asked?.place.list === "needs" ? asked.place.need : null;

/** The Finding kept in its place while asked, for `foundToday`; null otherwise. */
export const leavingFinding = (asked: Asking | null): ExecutionCard | null =>
  asked?.place.list === "found" ? asked.place.work : null;

/** The work a notice opened on Needs you, kept in its place while asked; null otherwise. */
export const leavingOpened = (asked: Asking | null): ExecutionCard | null =>
  asked?.place.list === "opened" ? asked.place.work : null;
