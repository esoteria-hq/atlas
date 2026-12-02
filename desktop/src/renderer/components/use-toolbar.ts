// A row of keys that is one Tab stop (WAI-ARIA toolbar; REDESIGN-R5 15.25, FIX-SPEC-R5 R28): Tab
// reaches the toolbar once, on the key last used (the first at rest), and ←/→, Home and End move
// between its keys. A disabled or hidden key is skipped. Used for a chat message's keys, so Tab
// crosses a message in one stop.
import { type KeyboardEvent, useEffect, useRef } from "react";

const keysIn = (bar: HTMLElement): HTMLButtonElement[] =>
  [...bar.querySelectorAll<HTMLButtonElement>("button")].filter(
    (key) =>
      !key.disabled &&
      key.getAttribute("aria-hidden") !== "true" &&
      getComputedStyle(key).visibility !== "hidden",
  );

/** One key takes Tab; the rest are reached by the arrows. */
function settle(bar: HTMLElement, current?: HTMLElement | null) {
  const keys = keysIn(bar);
  const stop = keys.find((key) => key === current) ?? keys[0];
  for (const key of bar.querySelectorAll<HTMLButtonElement>("button"))
    key.tabIndex = key === stop ? 0 : -1;
}

export function useToolbar<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  // After every render, so a key that becomes usable (a message the engine now has) joins.
  useEffect(() => {
    if (ref.current) settle(ref.current, ref.current.querySelector<HTMLElement>('[tabindex="0"]'));
  });
  const onKeyDown = (event: KeyboardEvent<T>) => {
    const bar = ref.current;
    if (!bar) return;
    const keys = keysIn(bar);
    const at = keys.findIndex((key) => key === document.activeElement);
    if (at < 0) return;
    const next =
      event.key === "ArrowRight"
        ? keys[(at + 1) % keys.length]
        : event.key === "ArrowLeft"
          ? keys[(at - 1 + keys.length) % keys.length]
          : event.key === "Home"
            ? keys[0]
            : event.key === "End"
              ? keys.at(-1)
              : undefined;
    if (!next) return;
    event.preventDefault();
    settle(bar, next);
    next.focus();
  };
  const onFocus = () => {
    const bar = ref.current;
    if (bar && document.activeElement instanceof HTMLElement) settle(bar, document.activeElement);
  };
  return { ref, onKeyDown, onFocus };
}
