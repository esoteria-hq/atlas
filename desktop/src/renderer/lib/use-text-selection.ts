// Follows browser text selection inside a container element and reads its client bounds.
import { type RefObject, useEffect, useState } from "react";

interface SelectionRect {
  top: number;
  bottom: number;
  left: number;
  width: number;
  height: number;
}

interface PickedSelection<T> {
  data: T;
  rect: SelectionRect;
}

const sameRect = (a: SelectionRect, b: SelectionRect): boolean =>
  a.top === b.top &&
  a.bottom === b.bottom &&
  a.left === b.left &&
  a.width === b.width &&
  a.height === b.height;

/** Reads the active non-collapsed DOM range inside `container` using `read`. */
export function readContainedSelection<T>(
  container: HTMLElement | null,
  read: (range: Range, container: HTMLElement) => T | null,
): PickedSelection<T> | null {
  if (!container || typeof window === "undefined") return null;
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  if (!container.contains(range.startContainer) || !container.contains(range.endContainer)) {
    return null;
  }
  const data = read(range, container);
  if (data === null) return null;
  const box =
    typeof range.getBoundingClientRect === "function"
      ? range.getBoundingClientRect()
      : { top: 0, bottom: 0, left: 0, width: 0, height: 0 };
  return {
    data,
    rect: {
      top: box.top,
      bottom: box.bottom,
      left: box.left,
      width: box.width,
      height: box.height,
    },
  };
}

/** Tracks browser text selection within `containerRef` across DOM selection and scroll events. */
export function useTextSelection<T>(
  containerRef: RefObject<HTMLElement | null>,
  read: (range: Range, container: HTMLElement) => T | null,
  same: (a: T, b: T) => boolean,
): [PickedSelection<T> | null, () => void] {
  const [picked, setPicked] = useState<PickedSelection<T> | null>(null);

  useEffect(() => {
    const sync = () => {
      const next = readContainedSelection(containerRef.current, read);
      setPicked((prev) => {
        if (prev === null && next === null) return prev;
        if (
          prev !== null &&
          next !== null &&
          same(prev.data, next.data) &&
          sameRect(prev.rect, next.rect)
        ) {
          return prev;
        }
        return next;
      });
    };
    const onScroll = (event: Event) => {
      const container = containerRef.current;
      if (!container) return;
      if (
        event.target === document ||
        (event.target instanceof Node &&
          (event.target.contains(container) || container.contains(event.target)))
      ) {
        sync();
      }
    };
    document.addEventListener("selectionchange", sync);
    document.addEventListener("mouseup", sync);
    document.addEventListener("keyup", sync);
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    window.addEventListener("resize", sync);
    return () => {
      document.removeEventListener("selectionchange", sync);
      document.removeEventListener("mouseup", sync);
      document.removeEventListener("keyup", sync);
      document.removeEventListener("scroll", onScroll, { capture: true });
      window.removeEventListener("resize", sync);
    };
  }, [containerRef, read, same]);

  const clear = () => {
    if (typeof window !== "undefined") window.getSelection()?.removeAllRanges();
    setPicked(null);
  };

  return [picked, clear];
}
