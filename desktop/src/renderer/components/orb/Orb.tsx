// The orb: Atlas's presence, drawn by the one orb engine (atlas-orb.js); decorative.
import { useEffect, useRef } from "react";
import { useTheme } from "../../store/theme";
import { $windowShown } from "../../store/window-visibility";
import { createAtlasOrb, type AtlasOrb, type AtlasOrbState } from "./atlas-orb.js";

export type OrbState = AtlasOrbState;

export function Orb({
  size = 30,
  state = "idle",
  level,
}: {
  size?: number | undefined;
  state?: OrbState | undefined;
  level?: "full" | "small" | undefined;
}) {
  const { resolved } = useTheme();
  const ground: "paper" | "void" = resolved === "dark" ? "void" : "paper";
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
    });
    orb.current = drawn;
    let seen = true;
    let focused = document.hasFocus();
    const follow = () => {
      if (!seen || document.hidden || !$windowShown.get()) drawn.pause();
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
    const stopShown = $windowShown.listen(follow);
    document.addEventListener("visibilitychange", follow);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    follow();
    return () => {
      watch.disconnect();
      stopShown();
      document.removeEventListener("visibilitychange", follow);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
      drawn.dispose();
      orb.current = null;
      sync.current = () => undefined;
    };
  }, [size, level]);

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
