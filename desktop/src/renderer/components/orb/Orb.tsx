// The orb: Atlas's presence, drawn by the one orb engine (atlas-orb.js); decorative.
import { useEffect, useRef } from "react";
import { $about } from "../../store/about";
import { useTheme } from "../../store/theme";
import { $windowShown } from "../../store/window-visibility";
import { BEAD, createAtlasOrb, type AtlasOrb, type AtlasOrbState } from "./atlas-orb.js";

export type OrbState = AtlasOrbState;

/** With nothing going on it turns for the user, and rests when they are not there to see it. */
const RESTS: ReadonlySet<OrbState> = new Set(["idle", "alerting"]);

export function Orb({
  size = 30,
  state = "idle",
  level,
  bead = false,
  onDrawn,
}: {
  size?: number | undefined;
  state?: OrbState | undefined;
  level?: "full" | "small" | undefined;
  /** The bead of dark glass, on every theme: Atlas themself, not a mark on the page. */
  bead?: boolean | undefined;
  /** Given the drawn orb, and null as it goes: whoever turns it, lights it or tells it what it
   * hears (orb-hand.ts). Never a new function on a new draw. */
  onDrawn?: ((orb: AtlasOrb | null) => void) | undefined;
}) {
  const { resolved } = useTheme();
  const ground: "paper" | "void" = bead || resolved === "dark" ? "void" : "paper";
  const canvas = useRef<HTMLCanvasElement>(null);
  const orb = useRef<AtlasOrb | null>(null);
  const shown = useRef(state);
  const groundRef = useRef(ground);
  const sync = useRef<() => void>(() => undefined);

  useEffect(() => {
    const node = canvas.current;
    if (!node || !node.getContext("2d")) return; // jsdom has no canvas: the page still renders
    const drawn = createAtlasOrb(node, {
      size,
      state: shown.current,
      ground: groundRef.current,
      ...(level ? { level } : {}),
      ...(bead ? BEAD : {}),
    });
    orb.current = drawn;
    onDrawn?.(drawn);
    let seen = true;
    let focused = document.hasFocus();
    const follow = () => {
      if (!seen || document.hidden || !$windowShown.get()) drawn.pause();
      else if ((focused && $about.get()) || !RESTS.has(shown.current)) drawn.resume();
      else drawn.settle();
    };
    sync.current = follow;
    const watch = new IntersectionObserver(([entry]) => {
      seen = entry?.isIntersecting ?? true;
      follow();
    });
    const onFocus = () => {
      focused = true;
      follow();
    };
    const onBlur = () => {
      focused = false;
      follow();
    };
    watch.observe(node);
    const stopShown = $windowShown.listen(follow);
    const stopAbout = $about.listen(follow);
    document.addEventListener("visibilitychange", follow);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    follow();
    return () => {
      watch.disconnect();
      stopShown();
      stopAbout();
      document.removeEventListener("visibilitychange", follow);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
      drawn.dispose();
      orb.current = null;
      onDrawn?.(null);
      sync.current = () => undefined;
    };
  }, [size, level, bead, onDrawn]);

  useEffect(() => {
    shown.current = state;
    orb.current?.setState(state);
    sync.current();
  }, [state]);

  useEffect(() => {
    groundRef.current = ground;
    orb.current?.setGround(ground);
  }, [ground]);

  return (
    <canvas
      ref={canvas}
      width={size}
      height={size}
      style={{ width: size, height: size }}
      className="block flex-none"
      aria-hidden="true"
    />
  );
}

/** The orb as it is on every page, dark glass and all, standing still where the page has no sky
 * seat
 * for it: signing in, starting a plan, setting up. */
export function GlassOrb({ size, state }: { size: number; state?: OrbState }) {
  return (
    <span className="glass-orb">
      <Orb size={size} bead state={state} />
    </span>
  );
}
