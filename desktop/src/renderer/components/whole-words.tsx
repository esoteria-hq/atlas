// Words of the user's or an app's that may run long, on a card a yes is given to: never cut without
// saying so.
import { type ReactNode, useLayoutEffect, useState } from "react";
import { cn } from "../lib/utils";
import { Button } from "./ui/button";

/** The words whole: past six lines the rest is one press away. `within` draws them inside something
 * that is itself pressed, which the key stands beside. */
export function WholeWords({
  words,
  within,
}: {
  words: string;
  within?: ((shown: ReactNode) => ReactNode) | undefined;
}) {
  const [runsOn, setRunsOn] = useState(false);
  const [open, setOpen] = useState(false);
  // The words as drawn; none while they are being written.
  const [box, setBox] = useState<HTMLSpanElement | null>(null);
  useLayoutEffect(() => {
    if (!box || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (box.dataset.open === undefined) setRunsOn(box.scrollHeight > box.clientHeight + 1);
    });
    watch.observe(box);
    return () => watch.disconnect();
  }, [box]);
  const shown = (
    <span
      key={words}
      ref={setBox}
      data-open={open ? "" : undefined}
      className={cn("block text-pretty whitespace-pre-wrap", !open && "line-clamp-6")}
    >
      {words}
    </span>
  );
  return (
    <>
      {within ? within(shown) : shown}
      {runsOn && box && (
        <Button size="sm" variant="link" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show less" : "Read all"}
        </Button>
      )}
    </>
  );
}
