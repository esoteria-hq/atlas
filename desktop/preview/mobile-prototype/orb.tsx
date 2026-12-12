import { createContext, useContext, useEffect, useRef } from "react";
import { createAtlasOrb, type AtlasOrbState } from "../../src/renderer/components/orb/atlas-orb.js";

export const VoidGround = createContext(false);

export function Orb({
  size,
  state = "idle",
  book = null,
}: {
  book?: "grow" | "save" | null;
  size: number;
  state?: AtlasOrbState;
}) {
  const dark = useContext(VoidGround);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!canvas.current) return;
    const orb = createAtlasOrb(canvas.current, {
      level: "small",
      size,
      ground: dark ? "void" : "paper",
      state: dark ? "idle" : state,
      book: dark ? null : book,
      monochrome: dark,
      still: size < 64,
    });
    return () => orb.dispose();
  }, [dark, size, state, book]);
  return (
    <canvas
      aria-hidden="true"
      data-orb={state}
      data-book={book}
      ref={canvas}
      width={size}
      height={size}
      style={{ width: size, height: size }}
    />
  );
}
