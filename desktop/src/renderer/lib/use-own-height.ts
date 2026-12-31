// Says how tall an element's words are, as `--tall` on it, while it is open: a box that has to fit
// a height given to it can then glide to its own.
import { type RefObject, useLayoutEffect } from "react";

export function useOwnHeight(
  box: RefObject<HTMLElement | null>,
  words: RefObject<HTMLElement | null>,
  open: boolean,
): void {
  useLayoutEffect(() => {
    const node = box.current;
    const inner = words.current;
    if (!node || !inner || !open) return;
    const say = () => node.style.setProperty("--tall", `${inner.scrollHeight}px`);
    say();
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(say);
    for (const child of inner.children) sized?.observe(child);
    return () => {
      sized?.disconnect();
      node.style.removeProperty("--tall");
    };
  }, [box, words, open]);
}
