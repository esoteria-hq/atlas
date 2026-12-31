// The window's Space key, pressed alone and outside any field or open window: `onSpace` runs
// with when it was pressed (the event's own time), and says whether it took the press.
import { useEffect, useRef } from "react";

const FIELD = "input, textarea, select, [contenteditable]:not([contenteditable='false'])";
const OPEN = '[role="dialog"], [data-takeover]';

export function useBareSpace(onSpace: (at: number) => boolean): void {
  const act = useRef(onSpace);
  useEffect(() => {
    act.current = onSpace;
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key !== " " || event.repeat || event.defaultPrevented) return;
      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
      if (event.target instanceof Element && event.target.closest(FIELD)) return;
      if (document.querySelector(OPEN)) return;
      if (act.current(event.timeStamp)) event.preventDefault();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
}
