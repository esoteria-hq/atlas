// Follows the pointer from a press until it is let go. Escape puts back what the pull changed, and
// what was under it hears neither the key nor the letting go.
let held: AbortController | null = null;

export function untilLetGo({
  move,
  drop,
  back,
}: {
  move: (event: PointerEvent) => void;
  drop: (event: PointerEvent) => void;
  back: () => void;
}): void {
  // One hand, one pull: a press whose letting go was never heard is over by the next.
  held?.abort();
  const on = new AbortController();
  held = on;
  const { signal } = on;
  const end = () => on.abort();
  window.addEventListener("pointermove", move, { signal });
  window.addEventListener(
    "pointerup",
    (event) => {
      end();
      drop(event);
    },
    { signal },
  );
  const off = () => {
    end();
    back();
  };
  window.addEventListener("pointercancel", off, { signal });
  window.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      off();
    },
    { signal, capture: true },
  );
}
