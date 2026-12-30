// A file dragged over the window, for a page that has somewhere to let it go.
import { useEffect, useEffectEvent, useState } from "react";

const carries = (event: DragEvent) => event.dataTransfer?.types.includes("Files") ?? false;

/** Whether a file is over the window; `onComing` runs as one comes in. Let go anywhere the page has
 * no place for it, it does nothing, rather than open in the window. */
export function useFileOverWindow(onComing: () => void): boolean {
  const [over, setOver] = useState(false);
  const coming = useEffectEvent(onComing);
  useEffect(() => {
    const enter = (event: DragEvent) => {
      if (event.relatedTarget !== null || !carries(event)) return;
      setOver(true);
      coming();
    };
    const leave = (event: DragEvent) => {
      if (event.relatedTarget === null) setOver(false);
    };
    const move = (event: DragEvent) => {
      if (carries(event)) event.preventDefault();
    };
    const drop = (event: DragEvent) => {
      if (carries(event)) event.preventDefault();
      setOver(false);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", move);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", move);
      window.removeEventListener("drop", drop);
    };
  }, []);
  return over;
}
