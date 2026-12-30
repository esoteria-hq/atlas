// How the orb goes from the sky to a box and back: it is one element, sitting in a box's seat at
// rest and in a layer over the window while it moves, so nothing on a page can cut it or cover it.
// It is carried by a spring to where its seat is now, so a page still arriving under it, a second
// move before the first is done, or a hand letting go of it all carry on from where it is.
import { atom } from "nanostores";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { allSeats, onSeats, seatNow } from "../../store/orb-seat";

const SIDE = 40;

/** Across is quicker than down, so it comes round in an arc. */
const GLIDE = { across: 310, down: 200, ease: 1 };
const THROWN = { across: 190, down: 170, ease: 0.62 };
const HELD = { across: 1_100, down: 1_100, ease: 0.86 };

/** Where the user set it down, across and down the window (0 to 1); null for the sky. */
export const $perch = atom<{ x: number; y: number } | null>(null);

/** Set down this near the sun, it is back in the sky. */
const HOMING = 90;

/** True while it is out of its seat, by itself or in the hand. */
export const $inAir = atom<"glide" | "held" | null>(null);

let home: HTMLElement | null = null;
let air: HTMLElement | null = null;
let rested: HTMLElement | null = null;
let goal: HTMLElement | null = null;
let hand: { x: number; y: number } | null = null;
let spring = GLIDE;
/** How far it is from where it is going, and how fast it moves. */
let off = { x: 0, y: 0, vx: 0, vy: 0 };
let at = { x: 0, y: 0 };
let frame: Cancel | null = null;
let last = 0;
let left = 0;
let roll: ((across: number, over: number) => void) | null = null;

/** The one element the orb is drawn in, so it is never drawn again as it moves. */
export function orbHome(): HTMLElement {
  if (home) return home;
  home = document.createElement("span");
  home.className = "orb-home";
  onSeats(settle);
  return home;
}

/** Tells whoever draws the orb how far it has travelled, so it rolls as it goes. */
export function onTravel(run: ((across: number, over: number) => void) | null): void {
  roll = run;
}

function layer(): HTMLElement {
  if (!air?.isConnected) {
    air = document.createElement("div");
    air.className = "orb-air";
    air.dataset.orbAir = "";
    document.body.append(air);
  }
  return air;
}

/** Moves it without the browser forgetting its focus; where it can't, focus is given back. */
function put(into: HTMLElement): void {
  const one = orbHome();
  if (one.parentElement === into) return;
  const moves = into as HTMLElement & { moveBefore?: (node: Node, child: Node | null) => void };
  if (one.isConnected && into.isConnected && moves.moveBefore) {
    try {
      moves.moveBefore(one, null);
      return;
    } catch {
      // Not from here: the plain way, below.
    }
  }
  const focused = document.activeElement;
  into.append(one);
  if (focused instanceof HTMLElement && one.contains(focused))
    focused.focus({ preventScroll: true });
}

const placeOf = (seat: HTMLElement): { x: number; y: number } | null => {
  const box = seat.getBoundingClientRect();
  return box.width
    ? { x: box.left + (box.width - SIDE) / 2, y: box.top + (box.height - SIDE) / 2 }
    : null;
};

const inWindow = (x: number, side: number) => Math.min(Math.max(x, -SIDE), side);

function draw(): void {
  orbHome().style.transform = `translate3d(${at.x}px, ${at.y}px, 0)`;
}

/** Out of its seat, to where it already is on the screen. */
function lift(): void {
  if (!rested) return;
  const from = placeOf(rested);
  if (from) at = { x: inWindow(from.x, innerWidth), y: inWindow(from.y, innerHeight) };
  rested = null;
  off = { x: 0, y: 0, vx: 0, vy: 0 };
  put(layer());
  draw();
}

function land(seat: HTMLElement): void {
  frame?.();
  frame = null;
  rested = seat;
  goal = seat;
  put(seat);
  orbHome().style.transform = "";
  $inAir.set(null);
}

let owed = false;

/** Search or ask was opened from the orb's own menu: put away, it owes the orb the focus. */
export const oweFocus = (): void => void (owed = true);

export const owesFocus = (): boolean => owed;

/** In the field of Search or ask it is no key. */
function rest(inField: boolean): void {
  const one = orbHome();
  if (one.inert === inField) return;
  one.inert = inField;
  if (inField || !owed) return;
  after(0, () => {
    if (one.inert) return;
    owed = false;
    const { activeElement } = document;
    if (!activeElement || activeElement === document.body)
      one.querySelector("button")?.focus({ preventScroll: true });
  });
}

function settle(): void {
  const seat = seatNow();
  for (const one of allSeats()) one.toggleAttribute("data-away", one !== seat);
  rest(seat?.dataset.orbSeat === "find");
  if (hand || seat === goal) {
    if (seat) goal = seat;
    return;
  }
  const first = !rested && !home?.isConnected;
  if (seat && first) return land(seat);
  lift();
  goal = seat ?? null;
  // Between two pages: it waits where it is.
  if (!seat) return;
  const to = placeOf(seat);
  if (!to || prefersReducedMotion()) return land(seat);
  off = { x: at.x - to.x, y: at.y - to.y, vx: off.vx, vy: off.vy };
  spring = GLIDE;
  go("glide");
}

function go(how: "glide" | "held"): void {
  $inAir.set(how);
  if (frame) return;
  last = performance.now();
  left = last;
  frame = nextFrame(step);
}

const STEP = 1 / 240;

function step(): void {
  frame = null;
  const now = performance.now();
  // A slow frame, a page being drawn, holds it back rather than skipping it ahead; one after
  // another and it catches up.
  const most = 0.05 + Math.max(0, now - left - 600) / 4_000;
  const dt = Math.min(most, Math.max(0, (now - last) / 1000));
  last = now;
  const to = hand ?? (goal && placeOf(goal));
  if (!to) {
    if (goal) land(goal);
    return;
  }
  const { across, down, ease } = spring;
  for (let rest = dt; rest > 0; rest -= STEP) {
    const by = Math.min(rest, STEP);
    off.vx += (-across * off.x - 2 * ease * Math.sqrt(across) * off.vx) * by;
    off.vy += (-down * off.y - 2 * ease * Math.sqrt(down) * off.vy) * by;
    off.x += off.vx * by;
    off.y += off.vy * by;
  }
  const was = at;
  at = { x: to.x + off.x, y: to.y + off.y };
  roll?.((at.x - was.x) / 26, (at.y - was.y) / 60);
  const still = Math.hypot(off.x, off.y) < 0.6 && Math.hypot(off.vx, off.vy) < 20;
  if (still && !hand && goal) return land(goal);
  draw();
  frame = nextFrame(step);
}

/** The middle of the orb on the screen; null before it is drawn. */
export function orbSpot(): { x: number; y: number } | null {
  const box = home?.isConnected ? home.getBoundingClientRect() : null;
  return box?.width ? { x: box.left + box.width / 2, y: box.top + box.height / 2 } : null;
}

/** The shell has gone and its orb with it: the next is drawn in its box at once. */
export function retire(): void {
  frame?.();
  frame = null;
  hand = null;
  rested = null;
  goal = null;
  home?.remove();
  $inAir.set(null);
}

/** Taken in the hand at a point of the window. */
export function carry(x: number, y: number): void {
  const next = { x: x - SIDE / 2, y: y - SIDE / 2 };
  if (!hand) lift();
  const to = hand ?? next;
  // The hand moves on; the orb stays where it is and follows.
  off = hand
    ? { ...off, x: off.x + to.x - next.x, y: off.y + to.y - next.y }
    : { ...off, x: at.x - next.x, y: at.y - next.y };
  hand = next;
  spring = HELD;
  if (prefersReducedMotion()) off = { x: 0, y: 0, vx: 0, vy: 0 };
  go("held");
}

/** Let go: it goes back to where it belongs, with the speed the hand gave it. Set down in the open
 * (`stays`) it belongs there from now on, until it is set down by the sun. */
export function letGo(stays = false): void {
  if (!hand) return;
  const { x, y } = { x: hand.x + SIDE / 2, y: hand.y + SIDE / 2 };
  hand = null;
  if (stays) {
    const sky = allSeats().find((one) => one.dataset.orbSeat === "sun");
    const sun = sky && placeOf(sky);
    const back = sun && Math.hypot(sun.x + SIDE / 2 - x, sun.y + SIDE / 2 - y) < HOMING;
    $perch.set(back ? null : { x: x / innerWidth, y: y / innerHeight });
  }
  const seat = seatNow();
  goal = seat ?? null;
  const to = seat && placeOf(seat);
  if (!seat) return;
  if (!to || prefersReducedMotion()) return land(seat);
  off = { ...off, x: at.x - to.x, y: at.y - to.y };
  spring = THROWN;
  go("glide");
}
