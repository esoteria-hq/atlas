// The capsule's orb (brand v5): the one orb engine the logo, the website and the main window use
// (components/orb/atlas-orb.js, "one engine for every render, no deviation", Akash 2026-10-09),
// drawn on the capsule's void (the engine's `ink` ground, as the website's void pill). At 22px it
// speaks the small orb's light language: the sphere holds still and light passing over its dots says
// what Atlas is doing. The engine follows Reduce Motion and the screen's pixel ratio live; held (not
// painting) while the capsule is parked.
import { useEffect, useRef } from "react";
import {
  type AtlasOrb,
  type AtlasOrbState,
  createAtlasOrb,
} from "../../../components/orb/atlas-orb.js";

/** The orb's side in the capsule (capsule-v5.css's `.capsule-orb`). */
export const ORB_PX = 22;

/** What the capsule's orb can say: each is the engine state of the same name. */
export type CapsuleOrbState = "listening" | "thinking" | "working" | "idle";

export const ENGINE_STATE: Record<CapsuleOrbState, AtlasOrbState> = {
  listening: "listening",
  thinking: "thinking",
  working: "working",
  idle: "idle",
};

const SAYS: Record<CapsuleOrbState, string> = {
  listening: "Atlas is listening",
  thinking: "Atlas is thinking",
  working: "Atlas is working",
  idle: "Atlas is done",
};

/** `paused`: hold the frame on screen and paint nothing more (the parked capsule). `says`: its
 * words where the state's own say less ("Atlas is waiting for you"). */
export function CapsuleOrb({
  state,
  paused,
  says,
}: {
  state: CapsuleOrbState;
  paused: boolean;
  says?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const orb = useRef<AtlasOrb | null>(null);
  const first = useRef(state);

  useEffect(() => {
    const node = canvas.current;
    if (!node || !node.getContext("2d")) return; // jsdom: no canvas
    const drawn = createAtlasOrb(node, {
      size: ORB_PX,
      state: ENGINE_STATE[first.current],
      ground: "ink",
    });
    orb.current = drawn;
    return () => {
      drawn.dispose();
      orb.current = null;
    };
  }, []);

  useEffect(() => orb.current?.setState(ENGINE_STATE[state]), [state]);

  useEffect(() => {
    if (paused) orb.current?.pause();
    else orb.current?.resume();
  }, [paused]);

  return (
    <canvas
      ref={canvas}
      className="capsule-orb"
      width={ORB_PX}
      height={ORB_PX}
      role="img"
      aria-label={says ?? SAYS[state]}
      data-state={state}
      data-paused={paused || undefined}
    />
  );
}
