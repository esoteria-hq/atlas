// The orb: Atlas's presence, drawn by the one orb engine the logo and the website use
// (atlas-orb.js, brand v5). Below 64px the sphere holds still and light passing over its dots tells
// the state. It pauses whenever it is off screen or the window is hidden, and an idle orb settles
// (its light eases to rest over about 300 ms, then stops) while Atlas is behind another app: a
// quiet page costs almost nothing (Akash, 2026-10-14). A state that is doing something, working or
// alerting, keeps moving so it still reads from across the room; focus moves the orb again at once.
// Reduced motion draws one still frame. Decorative: the words beside it say what Atlas is doing.
import { useEffect, useRef } from "react";
import { createAtlasOrb, type AtlasOrb, type AtlasOrbState } from "./atlas-orb.js";

export type OrbState = AtlasOrbState;

export function Orb({ size = 30, state = "idle" }: { size?: number; state?: OrbState }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const orb = useRef<AtlasOrb | null>(null);
  const shown = useRef(state);
  const sync = useRef<() => void>(() => undefined);

  useEffect(() => {
    const node = canvas.current;
    if (!node || !node.getContext("2d")) return; // jsdom has no canvas: the page still renders
    const drawn = createAtlasOrb(node, { size, state: shown.current, ground: "paper" });
    orb.current = drawn;
    let seen = true;
    let focused = document.hasFocus();
    const follow = () => {
      if (!seen || document.hidden) drawn.pause();
      else if (focused || shown.current !== "idle") drawn.resume();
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
    document.addEventListener("visibilitychange", follow);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    follow();
    return () => {
      watch.disconnect();
      document.removeEventListener("visibilitychange", follow);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
      drawn.dispose();
      orb.current = null;
      sync.current = () => undefined;
    };
    // The state follows below without rebuilding the dots.
  }, [size]);

  useEffect(() => {
    shown.current = state;
    orb.current?.setState(state);
    sync.current(); // idle may settle now, or a working orb move again
  }, [state]);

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
