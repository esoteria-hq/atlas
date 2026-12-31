// How many things of one height a box has room for, read again as the box changes size.
import { type RefObject, useLayoutEffect, useState } from "react";

export function useRoom(
  box: RefObject<HTMLElement | null>,
  /** One thing's height in px, its gap included. */
  each: number,
  /** Where nothing can be measured. */
  unknown: number,
): number {
  const [room, setRoom] = useState(unknown);
  useLayoutEffect(() => {
    const node = box.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const read = () => {
      if (node.clientHeight > 0) setRoom(Math.floor((node.clientHeight + 1) / each));
    };
    read();
    const sized = new ResizeObserver(read);
    sized.observe(node);
    return () => sized.disconnect();
  }, [box, each]);
  return room;
}
