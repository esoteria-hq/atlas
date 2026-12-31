// How much room something is given, for what is laid out by it rather than by its words.
import { type RefObject, useLayoutEffect, useState } from "react";

export function useGivenRoom(
  ref: RefObject<HTMLElement | null>,
  before: { width: number; height: number },
): { width: number; height: number } {
  const [room, setRoom] = useState(before);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = node;
      if (width && height)
        setRoom((was) => (was.width === width && was.height === height ? was : { width, height }));
    };
    measure();
    const sized = new ResizeObserver(measure);
    sized.observe(node);
    return () => sized.disconnect();
  }, [ref]);
  return room;
}
