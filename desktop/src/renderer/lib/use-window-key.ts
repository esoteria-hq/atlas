// Subscribes to a Cmd/Ctrl+<key> shortcut on the window while mounted.
import { useEffect, useRef } from "react";

/** Calls `onPress` on Cmd+<key> or Ctrl+<key> (without Alt), keeping the latest callback fresh. */
export function useModKey(key: string, onPress: () => void): void {
  const latest = useRef(onPress);
  useEffect(() => {
    latest.current = onPress;
  });
  useEffect(() => {
    const target = key.toLowerCase();
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === target) {
        event.preventDefault();
        latest.current();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [key]);
}
