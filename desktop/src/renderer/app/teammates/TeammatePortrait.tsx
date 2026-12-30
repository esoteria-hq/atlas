// A teammate drawn as an engraver would sign for them: their mark at the middle of a rosette of
// fine lines, as on a banknote, turned from their own name so no two are alike, and one name looks
// the same everywhere. Their name always stands beside it, so it is hidden from a screen reader.
// Under the hand its laces turn against each other and open, as an engraving does
// when it is tilted to the light.
import type { FocusEvent, PointerEvent } from "react";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { markOf, TEAMMATE_MARKS } from "./teammate-marks";
import "./portrait.css";

/** A steady run of numbers for a name, 0 to 1, the same on every computer (FNV-1a, then a step). */
function numbersOf(name: string): () => number {
  let state = 0x811c9dc5;
  for (const letter of name.trim().toLowerCase()) {
    state ^= letter.codePointAt(0) ?? 0;
    state = Math.imul(state, 0x01000193);
  }
  return () => {
    state = Math.imul(state ^ (state >>> 15), 0x2c1b3c6d);
    state = Math.imul(state ^ (state >>> 12), 0x297a2d39);
    state ^= state >>> 15;
    return (state >>> 0) / 0x1_0000_0000;
  };
}

/** One line of a rosette: a circle at `from` that swells `waves` times by `by`, and again, less,
 * `twice` as often, which is what gives each its own lace. */
function line({
  from,
  by,
  waves,
  second,
  twice,
}: Record<"from" | "by" | "waves" | "second" | "twice", number>): string {
  const steps = 108;
  return `M${Array.from({ length: steps }, (_, i) => {
    const at = (i / steps) * 2 * Math.PI;
    const r = from + by * Math.sin(waves * at) + second * Math.sin(waves * twice * at);
    return `${(r * Math.cos(at)).toFixed(1)} ${(r * Math.sin(at)).toFixed(1)}`;
  }).join("L")}Z`;
}

const kept = new Map<string, Rosette>();

/** How far round a line is laid over itself, which is what the eye tells two rosettes apart by. */
const SPREADS = [0.42, 0.62, 0.8, 1] as const;

interface Rosette {
  kind: number;
  turn: number;
  lace: Lace[];
}

interface Lace {
  d: string;
  copies: number;
  step: number;
}

/** Which of the few shapes a name's rosette is at a glance. */
export const rosetteKind = (name: string): number => rosetteOf(name.trim().toLowerCase()).kind;

/** A name's own rosette: an outer lace and an inner one, each a line laid over itself, turned. */
function rosetteOf(name: string): Rosette {
  const known = kept.get(name);
  if (known) return known;
  const next = numbersOf(name);
  const pick = (from: number, to: number) => from + Math.floor(next() * (to - from + 1));
  const waves = pick(3, 9);
  const copies = pick(6, 9);
  // Laid all the way round, a line closes into a ring; part of the way, its petals stay open.
  const kind = pick(0, SPREADS.length - 1);
  const spread = SPREADS[kind] ?? 1;
  const inside = pick(3, 9);
  const rosette = {
    kind,
    turn: Math.round(next() * 360),
    lace: [
      {
        d: line({
          from: 36,
          by: 5 + (next() * 24) / waves,
          waves,
          second: next() * 3,
          twice: pick(2, 3),
        }),
        copies,
        step: (360 / waves / copies) * spread,
      },
      {
        d: line({ from: 25, by: 2.2 + next() * 3, waves: inside, second: 0, twice: 1 }),
        copies: 4,
        step: 360 / inside / 4,
      },
    ],
  };
  kept.set(name, rosette);
  return rosette;
}

/** How a portrait stands: how far its laces are turned against each other, and how far each line's
 * copies are spread. */
interface Tilt {
  turn: number;
  open: number;
}

const FLAT: Tilt = { turn: 0, open: 0 };
/** Degrees each lace turns, and how much further apart its copies come, at the most. */
const OUTER = { way: 9, more: 0.55 };
const INNER = { way: -15, more: 0.8 };
const EASE = 0.16;

const tilts = new WeakMap<Element, { now: Tilt; to: Tilt; moving: boolean }>();

function draw(portrait: Element, { turn, open }: Tilt): void {
  for (const lace of portrait.querySelectorAll("[data-lace]")) {
    const { way, more } = lace.getAttribute("data-lace") === "outer" ? OUTER : INNER;
    for (const line of lace.querySelectorAll("path")) {
      const at = Number(line.dataset.at) + Number(line.dataset.step) * (1 + open * more);
      line.setAttribute("transform", `rotate(${(at + turn * way).toFixed(2)})`);
    }
  }
}

/** Tilts the portrait on a card toward `to`, a little each frame, until it is there. */
function tilt(card: HTMLElement, to: Tilt): void {
  const portrait = card.querySelector("[data-teammate-portrait]");
  if (!portrait || prefersReducedMotion()) return;
  const held = tilts.get(portrait) ?? { now: FLAT, to, moving: false };
  held.to = to;
  tilts.set(portrait, held);
  if (held.moving) return;
  held.moving = true;
  const step = () => {
    const turn = held.to.turn - held.now.turn;
    const open = held.to.open - held.now.open;
    const there = Math.abs(turn) < 0.004 && Math.abs(open) < 0.004;
    held.now = there
      ? held.to
      : { turn: held.now.turn + turn * EASE, open: held.now.open + open * EASE };
    held.moving = !there && portrait.isConnected;
    draw(portrait, held.now);
    if (held.moving) nextFrame(step);
  };
  nextFrame(step);
}

/** What a card spreads to have its portrait answer the pointer anywhere on it, and the keyboard. */
export const underTheHand = {
  onPointerMove: (event: PointerEvent<HTMLElement>) => {
    const card = event.currentTarget;
    const box = card.querySelector("[data-teammate-portrait]")?.getBoundingClientRect();
    if (event.pointerType === "touch" || !box?.width) return;
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    tilt(card, {
      turn: Math.max(-1.4, Math.min(1.4, x)),
      open: Math.max(0, 1 - Math.hypot(x, y) * 0.7),
    });
  },
  onPointerLeave: (event: PointerEvent<HTMLElement>) => tilt(event.currentTarget, FLAT),
  onFocus: (event: FocusEvent<HTMLElement>) => {
    if (document.documentElement.dataset.keyboard !== undefined)
      tilt(event.currentTarget, { turn: 0, open: 0.7 });
  },
  onBlur: (event: FocusEvent<HTMLElement>) => tilt(event.currentTarget, FLAT),
};

export function TeammatePortrait({
  name,
  color,
  working = false,
  joining = false,
  className,
}: {
  name: string;
  /** The mark's stored id (`avatar_color`). */
  color?: string | null | undefined;
  working?: boolean | undefined;
  /** They are being added this moment: the laces turn until they are. */
  joining?: boolean | undefined;
  className?: string | undefined;
}) {
  const id = markOf(color);
  const mark = TEAMMATE_MARKS.find((one) => one.id === id) ?? TEAMMATE_MARKS[0];
  const { lace, turn } = rosetteOf(name.trim().toLowerCase());
  return (
    <svg
      viewBox="-50 -50 100 100"
      aria-hidden="true"
      data-teammate-portrait=""
      data-teammate-mark={id}
      data-joining={joining ? "" : undefined}
      className={cn("teammate-portrait block overflow-visible text-ink", className)}
    >
      <g fill="none" stroke="currentColor" strokeWidth="0.55" opacity="0.62">
        {lace.map(({ d, copies, step }, which) => (
          <g key={which} data-lace={which === 0 ? "outer" : "inner"}>
            {Array.from({ length: copies }, (_, i) => (
              <path
                key={i}
                d={d}
                data-at={turn}
                data-step={(i * step).toFixed(1)}
                transform={`rotate(${(turn + i * step).toFixed(1)})`}
              />
            ))}
          </g>
        ))}
      </g>
      <circle r="19" fill="var(--color-paper-2)" stroke="currentColor" strokeWidth="0.9" />
      {/* Turned by the name too, so two who wear one mark still differ in the rail's own terms. */}
      <g transform={`rotate(${turn}) scale(1.36)`}>
        <g
          fill="currentColor"
          data-teammate-working={working ? "" : undefined}
          className={cn(working && "animate-[spin_6s_linear_infinite] motion-reduce:animate-none")}
          style={{ transformOrigin: "0 0" }}
        >
          {mark.dots.map(([x, y, r]) => (
            <circle key={`${x},${y}`} cx={x.toFixed(2)} cy={y.toFixed(2)} r={r} />
          ))}
        </g>
      </g>
    </svg>
  );
}
