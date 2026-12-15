// Follows window Cmd/Ctrl+<key> presses and prevents default when `onTrigger` claims one.
import { useEffect } from "react";

export function useCommandShortcut(key: string, onTrigger: () => boolean): void {
  useEffect(() => {
    const target = key.toLowerCase();
    const onKey = (event: KeyboardEvent) => {
      if (
        event.isComposing ||
        event.defaultPrevented ||
        event.altKey ||
        event.shiftKey ||
        !(event.metaKey || event.ctrlKey) ||
        event.key.toLowerCase() !== target
      ) {
        return;
      }
      if (onTrigger()) event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [key, onTrigger]);
}
