// The light under the user's hand. A tile the pointer is on is given a disc of dots (`.print`,
// main-window.css), behind what is on it, and the disc is slid to the pointer: painted once,
// moved by
// the graphics card, so a card is never drawn again as the hand crosses it, and where the hand
// isn't
// nothing is drawn. The dots stand on a lattice, so the disc goes from one of its points to the
// next and the dots themselves keep still. A main key is lit from the hand's side by `--hand-x`.
// One listener for the window. A page walked under a still hand moves the light as a hand does.
import { useEffect, useRef } from "react";
import { type Cancel, nextFrame, oneTimer } from "./timers";

const TILES = ".leaf, .leaf-art, .meeting-leaf";
const KEYS = ".btn-primary, .btn-yes";
/** A page that hasn't moved for this long has stopped. */
const RESTS_MS = 70;
/** A page has come in and stands still. */
const ARRIVES_MS = 420;

/** A small tile has a small light, or it is flooded. */
const reachOf = (box: DOMRect) =>
  Math.min(230, Math.max(96, Math.min(box.width, box.height) * 1.1));

/** The nearest point of the dots' lattice, which repeats every (2, 4) and (4, -2) pixels. */
export function onLattice(x: number, y: number): readonly [number, number] {
  const a = Math.round((x + 2 * y) / 10);
  const b = Math.round((2 * x - y) / 10);
  return [2 * a + 4 * b, 4 * a - 2 * b];
}

interface Light {
  readonly tile: HTMLElement;
  readonly print: HTMLElement;
  readonly disc: HTMLElement;
}

/** Made with everything already measured, so nothing is laid out twice. */
function light(tile: HTMLElement, box: DOMRect): Light {
  const print = document.createElement("span");
  print.className = "print";
  print.setAttribute("aria-hidden", "true");
  print.style.setProperty("--reach", `${Math.round(reachOf(box))}px`);
  const disc = document.createElement("i");
  print.append(disc);
  return { tile, print, disc };
}

/** A tile keeps its light once it has one, so a hand coming back adds nothing to the page. */
const lights = new WeakMap<HTMLElement, Light>();
function lightOf(tile: HTMLElement, box: DOMRect): Light {
  const one = lights.get(tile) ?? light(tile, box);
  lights.set(tile, one);
  return one;
}

const holds = (box: DOMRect, x: number, y: number) =>
  x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;

/** `page`: the page on the sheet; another one under a still hand is lit once it has come in. */
export function useHandLight(page?: string | number): void {
  const again = useRef<(() => void) | null>(null);
  useEffect(() => {
    const settle = oneTimer();
    settle.start(ARRIVES_MS, () => again.current?.());
    return settle.cancel;
  }, [page]);
  useEffect(() => {
    let frame: Cancel | null = null;
    let at: { x: number; y: number; on: Element | null } | null = null;
    let lit: Light | null = null;
    const settled = oneTimer();
    const out = () => {
      if (!lit) return;
      lit.print.dataset.gone = "";
      lit = null;
    };
    const slide = (one: Light, box: DOMRect, x: number, y: number) => {
      const [left, top] = onLattice(x - box.left, y - box.top);
      one.disc.style.transform = `translate3d(${left}px, ${top}px, 0)`;
      if (!one.print.isConnected) one.tile.append(one.print);
      delete one.print.dataset.gone;
    };
    const draw = () => {
      frame = null;
      const on = at && (at.on ?? document.elementFromPoint(at.x, at.y));
      const tile = on?.closest<HTMLElement>(TILES) ?? null;
      const key = on?.closest<HTMLElement>(KEYS);
      const box = tile?.getBoundingClientRect();
      const edge = key?.getBoundingClientRect().left;
      if (lit && (lit.tile !== tile || !lit.print.isConnected)) out();
      if (!at) return;
      if (tile && box) {
        lit = lightOf(tile, box);
        slide(lit, box, at.x, at.y);
      }
      if (key && edge !== undefined)
        key.style.setProperty("--hand-x", `${Math.round(at.x - edge)}px`);
    };
    // Things going by under a still hand: the light keeps its place on the one it is on, goes out
    // as
    // that one leaves, and is lit on the next once they stop. What only flies past is never lit.
    const follow = () => {
      frame = null;
      if (!at || !lit) return;
      const box = lit.tile.getBoundingClientRect();
      if (holds(box, at.x, at.y)) slide(lit, box, at.x, at.y);
      else out();
    };
    const soon = () => {
      frame?.();
      frame = nextFrame(draw);
    };
    again.current = () => {
      if (at) at.on = null;
      soon();
    };
    const move = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const { target } = event;
      at = { x: event.clientX, y: event.clientY, on: target instanceof Element ? target : null };
      if (!frame) frame = nextFrame(draw);
    };
    const walk = () => {
      if (!at) return;
      at.on = null;
      settled.start(RESTS_MS, soon);
      if (!frame) frame = nextFrame(follow);
    };
    const leave = () => {
      at = null;
      soon();
    };
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("scroll", walk, { passive: true, capture: true });
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("scroll", walk, { capture: true });
      document.documentElement.removeEventListener("pointerleave", leave);
      settled.cancel();
      frame?.();
      out();
    };
  }, []);
}
