// Escape while something is slid puts it back where it was taken up: during the drag, whatever has
// the focus, and on the slider itself after the arrows moved it. An Escape with nothing to put back
// goes on to what is open around it.
import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { KeyboardEvent } from "react";

export function usePutBack<T>({
  now,
  put,
  same = Object.is,
}: {
  now: T;
  /** Sets it to `was`, and lets go of it. */
  put: (was: T) => void;
  same?: (one: T, other: T) => boolean;
}) {
  const was = useRef(now);
  const [sliding, setSliding] = useState(false);
  const back = (event: { preventDefault(): void; stopPropagation(): void }) => {
    event.preventDefault();
    event.stopPropagation();
    setSliding(false);
    put(was.current);
  };
  const onKey = useEffectEvent((event: globalThis.KeyboardEvent) => {
    if (event.key === "Escape") back(event);
  });
  useEffect(() => {
    if (!sliding) return;
    const heard = (event: globalThis.KeyboardEvent) => onKey(event);
    const letGo = () => setSliding(false);
    window.addEventListener("keydown", heard, true);
    window.addEventListener("pointerup", letGo);
    window.addEventListener("pointercancel", letGo);
    return () => {
      window.removeEventListener("keydown", heard, true);
      window.removeEventListener("pointerup", letGo);
      window.removeEventListener("pointercancel", letGo);
    };
  }, [sliding]);
  return {
    /** In the hand: false once let go, and once put back though the pointer is still down. */
    sliding,
    takeUp: () => {
      was.current = now;
      setSliding(true);
    },
    onFocus: () => {
      if (!sliding) was.current = now;
    },
    onEscape: (event: KeyboardEvent): boolean => {
      if (event.key !== "Escape" || same(was.current, now)) return false;
      back(event);
      return true;
    },
  };
}
