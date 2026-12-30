// Something opened while it is wanted and closed when it is let go: a file held by its reader, a
// connection. `open` starts it and says how to close it, whether or not it ever opened.
import { useEffect, useRef, useState } from "react";

export interface Opening<T> {
  readonly ready: Promise<T>;
  readonly close: () => void;
}

/** What `open` opened of `from`; null until it has, "failed" when it couldn't. Without `from`
 * nothing is open. */
export function useOpened<From, T>(
  from: From | undefined,
  open: (from: From) => Opening<T>,
): T | "failed" | null {
  const [opened, setOpened] = useState<{ from: From; as: T | "failed" } | null>(null);
  const start = useRef(open);
  useEffect(() => {
    if (from === undefined) return;
    let live = true;
    const { ready, close } = start.current(from);
    void (async () => {
      const as = await ready.catch(() => "failed" as const);
      if (live) setOpened({ from, as });
    })();
    return () => {
      live = false;
      close();
    };
  }, [from]);
  return opened && opened.from === from ? opened.as : null;
}
