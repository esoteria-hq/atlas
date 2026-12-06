// A row of keys that is one Tab stop (a WAI-ARIA toolbar): ←/→, Home and End move between its keys.
import { type KeyboardEvent, useEffect, useRef } from "react";

const keysIn = (bar: HTMLElement): HTMLButtonElement[] =>
  [...bar.querySelectorAll<HTMLButtonElement>("button")].filter(
    (key) =>
      !key.disabled &&
      key.getAttribute("aria-hidden") !== "true" &&
      getComputedStyle(key).visibility !== "hidden",
  );

function settle(bar: HTMLElement, current?: HTMLElement | null) {
  const keys = keysIn(bar);
  const stop = keys.find((key) => key === current) ?? keys[0];
  for (const key of bar.querySelectorAll<HTMLButtonElement>("button"))
    key.tabIndex = key === stop ? 0 : -1;
}

export function useToolbar<T extends HTMLElement>() {
  const ref = useRef<T>(null);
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
