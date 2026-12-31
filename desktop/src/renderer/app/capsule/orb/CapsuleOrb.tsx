// The capsule's orb: the one orb engine (components/orb/atlas-orb.js) drawn at 22px on the void.
import { useEffect, useRef } from "react";
import {
  type AtlasOrb,
  type AtlasOrbState,
  BEAD,
  createAtlasOrb,
} from "../../../components/orb/atlas-orb.js";
import type { VoiceFrame } from "../wave";

/** The orb's side, as capsule-v5.css's `.capsule-orb` draws it. */
export const ORB_PX = 22;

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

export function CapsuleOrb({
  state,
  paused,
  says,
  voice,
}: {
  state: CapsuleOrbState;
  paused: boolean;
  says?: string | undefined;
  voice?: VoiceFrame | null | undefined;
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
      ...BEAD,
    });
    orb.current = drawn;
    return () => {
      drawn.dispose();
      orb.current = null;
    };
  }, []);

  useEffect(() => {
    orb.current?.setState(ENGINE_STATE[state]);
    orb.current?.setVoice(voice ?? null);
  }, [state, voice]);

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
