import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";

export function useEarlierFocus({
  list,
  known,
  long,
  available,
  done,
  focusFree,
}: {
  list: RefObject<HTMLElement | null>;
  known: ReadonlySet<string> | null;
  long: boolean;
  available: boolean;
  done: () => void;
  focusFree: (held: HTMLButtonElement | null) => boolean;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const removedWhileFocused = useRef(false);
  const attach = (element: HTMLButtonElement | null) => {
    button.current = element;
    if (!element) return;
    return () => {
      removedWhileFocused.current = document.activeElement === element;
      button.current = null;
    };
  };
  useEffect(() => {
    const moved = () => {
      removedWhileFocused.current = false;
    };
    document.addEventListener("focusin", moved, true);
    return () => document.removeEventListener("focusin", moved, true);
  }, []);
  useLayoutEffect(() => {
    const root = list.current;
    if (!known || !root) return;
    let stopped = false;
    const finish = () => {
      stopped = true;
      observer.disconnect();
      removedWhileFocused.current = false;
      done();
    };
    const handOff = () => {
      if (stopped) return;
      const active = document.activeElement;
      const ownsFocus =
        (active !== null && active === button.current) ||
        (active === document.body && removedWhileFocused.current);
      if (!ownsFocus) return finish();
      const rows = [
        ...root.querySelectorAll<HTMLButtonElement>("[data-list-key] > button:enabled"),
      ];
      const key = (row: HTMLButtonElement) => row.parentElement?.dataset.listKey ?? "";
      const target = root.dataset.earlierTarget;
      const destination = long
        ? target === undefined
          ? button.current
          : rows.find((row) => key(row) === target)
        : (rows.find((row) => !known.has(key(row))) ?? (available ? button.current : rows.at(-1)));
      if (!destination) {
        if (!target && !available) finish();
        return;
      }
      if (destination !== active && focusFree(button.current)) {
        destination.focus({ preventScroll: true });
        destination.scrollIntoView({ block: "nearest" });
      }
      finish();
    };
    const observer = new MutationObserver(handOff);
    observer.observe(root, { childList: true, subtree: true });
    queueMicrotask(handOff);
    return () => {
      stopped = true;
      observer.disconnect();
    };
  }, [available, done, focusFree, known, list, long]);
  return attach;
}
