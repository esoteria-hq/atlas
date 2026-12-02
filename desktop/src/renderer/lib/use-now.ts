// The clock for a page that says times relative to now ("in 20 min"), read again every `ms`.
import { useEffect, useState } from "react";
import { every } from "./timers";

export function useNow(ms: number): number {
  // React's compiler would cache the clock read below for good, as if time were an input that
  // never changes: every countdown and "in 20 min" stood still from the moment it was drawn.
  "use no memo";
  const [, tick] = useState(0);
  useEffect(() => every(ms, () => tick((n) => n + 1)), [ms]);
  // eslint-disable-next-line react/purity -- the clock's one reader, kept uncached by "use no memo"
  return new Date().getTime();
}
