// A thing the hand carries sideways to another place: how far it has come, until it is let go and
// the place it was let go at has taken it. Escape puts it back, and is nobody else's then.
import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { after, type Cancel } from "./timers";
import { PULL_PX } from "./use-ground";

export function useCarry() {
  const [by, setBy] = useState<number | null>(null);
  const moved = useRef(false);
  const stop = useRef<Cancel>(() => undefined);
  useEffect(() => () => stop.current(), []);

  /** `drop` is told how far it came; the thing stays there until what that returns settles. */
  const take = (
    event: ReactPointerEvent<HTMLElement>,
    { least, drop }: { least: number; drop: (by: number) => Promise<unknown> },
  ) => {
    if (event.button !== 0) return;
    stop.current();
    moved.current = false;
    const from = event.clientX;
    let now = 0;
    const move = (next: PointerEvent) => {
      now = Math.max(least, next.clientX - from);
      if (!moved.current && Math.abs(now) < PULL_PX) return;
      moved.current = true;
      setBy(now);
    };
    const done = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", back);
      window.removeEventListener("keydown", escape, true);
      // The press that ends a carry is still to come; it reads `carried` and is dropped.
      after(0, () => {
        moved.current = false;
      });
    };
    const back = () => {
      done();
      setBy(null);
    };
    const up = () => {
      if (!moved.current) return back();
      done();
      void drop(now).finally(() => setBy(null));
    };
    const escape = (pressed: KeyboardEvent) => {
      if (pressed.key !== "Escape" || !moved.current) return;
      pressed.preventDefault();
      pressed.stopPropagation();
      back();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", back);
    window.addEventListener("keydown", escape, true);
    stop.current = done;
  };
  return { by, take, carried: () => moved.current };
}
