// What the user's hand and voice do to the orb: it is lit from the pointer, rolls under it, turns
// with each letter typed in its box and swells as it hears them. Picked up and set down on a thing,
// it asks about that thing.
import { useStore } from "@nanostores/react";
import { useEffect, useRef, useState } from "react";
import type { AtlasOrb } from "./atlas-orb.js";
import { $inAir, carry, letGo, onTravel, orbHome, retire } from "./orb-air";
import { type Cancel, nextFrame } from "../../lib/timers";
import { $hearing, boxOf, comeTo, seatNow } from "../../store/orb-seat";
import { $voiceCall } from "../../store/voice-call";
import { $walked } from "../../store/walked";

/** How far the pointer's light reaches, and how far the orb is pulled before it comes away. */
const REACH = 260;
const PULL = 7;

let engine: AtlasOrb | null = null;

/** Takes hold of the one orb the shell draws. */
export const holdOrb = (orb: AtlasOrb | null): void => {
  engine = orb;
  // In the sky it rides on the air a little, in the frames it is drawn in anyway.
  orb?.onFrame((time) => {
    const up = seatNow()?.dataset.orbSeat === "sun" && $inAir.get() === null;
    orbHome().style.translate = up ? `0 ${(Math.sin(time * 0.9) * 2).toFixed(2)}px` : "";
  });
};

/** Turns the orb a little with something the user deals or walks along. */
export const turnOrb = (across: number): void => engine?.roll(across);

/** How far a page is walked for the orb to turn by one radian. */
const WALKED_PX = 90;

export function useOrbHand(): void {
  useEffect(() => {
    let frame: Cancel | null = null;
    let at: { x: number; y: number } | null = null;
    const light = () => {
      frame = null;
      if (!at) return;
      const box = orbHome().getBoundingClientRect();
      const x = at.x - (box.left + box.width / 2);
      const y = at.y - (box.top + box.height / 2);
      const far = Math.max(REACH, Math.hypot(x, y));
      engine?.lit(x / far, -y / far);
    };
    const move = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      at = { x: event.clientX, y: event.clientY };
      if (!frame) frame = nextFrame(light);
      if (event.target instanceof Node && orbHome().contains(event.target))
        engine?.roll(event.movementX / 13, event.movementY / 26);
    };
    const leave = () => engine?.lit(null);
    const write = (event: Event) => {
      const seat = seatNow();
      const { target } = event;
      if (!seat || !(target instanceof Node) || !boxOf(seat)?.contains(target)) return;
      const back = event instanceof InputEvent && event.inputType.startsWith("delete");
      engine?.roll(back ? -0.55 : 0.55);
    };
    const send = (event: Event) => {
      const seat = seatNow();
      if (seat && event.target === boxOf(seat)) engine?.roll(5);
    };
    const come = (event: FocusEvent) => event.target instanceof Node && comeTo(event.target);
    onTravel((across, over) => engine?.roll(across, over));
    const stopWalk = $walked.listen((now, was) => {
      const by = (now - (was ?? 0)) / WALKED_PX;
      if (now && Math.abs(by) < 4) engine?.roll(by);
    });
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    document.addEventListener("input", write, true);
    document.addEventListener("submit", send, true);
    document.addEventListener("focusin", come);
    return () => {
      onTravel(null);
      stopWalk();
      retire();
      frame?.();
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      document.removeEventListener("input", write, true);
      document.removeEventListener("submit", send, true);
      document.removeEventListener("focusin", come);
    };
  }, []);
}

/** Whether Atlas is hearing or speaking now, the orb following how loud. */
export function useOrbVoice(): "listening" | "speaking" | null {
  const typed = useStore($hearing);
  const { active } = useStore($voiceCall);
  const phase = active?.phase;
  const level = typed ?? (active ? Math.max(active.inputLevel, active.outputLevel) : null);
  useEffect(() => {
    engine?.setVoice(level === null ? null : { level: Math.min(1, level * 4) });
  }, [level]);
  if (typed !== null || phase === "listening") return "listening";
  return phase === "speaking" ? "speaking" : null;
}

/** What on a page can be asked about by setting the orb down on it. */
const THINGS = [
  "[data-orb-about]",
  "[data-walk-item]",
  ".card-frame",
  "article",
  "[data-rail-chats] .group\\/row",
  "main li",
  "main .leaf",
  "main [data-raw='row']",
].join(",");
const NAMES = "h2, h3, h4, b, strong, [data-content], [data-label], .font-medium";
const LONGEST = 70;

function thingAt(x: number, y: number): { on: HTMLElement; name: string } | null {
  const under = document.elementFromPoint(x, y);
  const on = under?.closest<HTMLElement>(THINGS);
  if (!on || on.closest("form, [role='dialog']")) return null;
  // A face's initials are drawn, not said.
  const words = [...on.querySelectorAll(NAMES)].find((one) => !one.closest("[aria-hidden='true']"));
  const said =
    on.dataset.orbAbout ??
    on.dataset.walkName ??
    words?.textContent ??
    on.getAttribute("aria-label") ??
    on.textContent;
  const name = (said ?? "").replace(/\s+/g, " ").trim();
  if (!name) return null;
  return { on, name: name.length > LONGEST ? `${name.slice(0, LONGEST).trimEnd()}…` : name };
}

interface Carried {
  /** What it is over, in the thing's own words; null over nothing. */
  over: string | null;
  side: "left" | "right";
}

/** Picking the orb up by its key. A press that doesn't pull is still a press. */
export function useCarry(ask: (about: string) => void) {
  const [carried, setCarried] = useState<Carried | null>(null);
  const pulled = useRef(false);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);
  const onPointerDown = (event: React.PointerEvent) => {
    // The menu opens on the press, not on the pointer going down, so the orb can be pulled.
    event.preventDefault();
    if (event.button !== 0 || event.ctrlKey) return;
    pulled.current = false;
    const from = { x: event.clientX, y: event.clientY };
    let on: HTMLElement | null = null;
    let name: string | null = null;
    const mark = (next: HTMLElement | null) => {
      if (on === next) return;
      on?.removeAttribute("data-orb-over");
      next?.setAttribute("data-orb-over", "");
      on = next;
    };
    const move = (now: PointerEvent) => {
      if (!pulled.current) {
        if (Math.hypot(now.clientX - from.x, now.clientY - from.y) < PULL) return;
        pulled.current = true;
        document.documentElement.dataset.orbHeld = "";
        orbHome().dataset.held = "";
      }
      carry(now.clientX, now.clientY);
      const thing = thingAt(now.clientX, now.clientY);
      mark(thing?.on ?? null);
      name = thing?.name ?? null;
      const side = now.clientX > innerWidth - 340 ? "left" : "right";
      setCarried((was) => (was?.over === name && was.side === side ? was : { over: name, side }));
    };
    const end = (drop: boolean) => {
      stop.current?.();
      if (!pulled.current) return;
      if (drop && name) ask(name);
      letGo(drop && !name);
    };
    const up = () => end(true);
    const lost = () => end(false);
    const key = (now: KeyboardEvent) => {
      if (now.key !== "Escape" || !pulled.current) return;
      now.preventDefault();
      now.stopPropagation();
      end(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", lost);
    window.addEventListener("blur", lost);
    window.addEventListener("keydown", key, true);
    stop.current = () => {
      stop.current = null;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", lost);
      window.removeEventListener("blur", lost);
      window.removeEventListener("keydown", key, true);
      mark(null);
      delete document.documentElement.dataset.orbHeld;
      delete orbHome().dataset.held;
      setCarried(null);
    };
  };
  /** False for the click that ends a pull. */
  const pressed = () => {
    const was = pulled.current;
    pulled.current = false;
    return !was;
  };
  return { carried, onPointerDown, pressed };
}
