import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";

export const activityKey = (node: EventTarget | null) =>
  node instanceof HTMLButtonElement ? (node.parentElement?.dataset.listKey ?? null) : null;

type RemovedFocus =
  | { kind: "pager"; node: HTMLButtonElement }
  | { kind: "row"; node: HTMLButtonElement; key: string };

export function useEarlierFocus({
  list,
  find,
  known,
  long,
  available,
  done,
  focusFree,
}: {
  list: RefObject<HTMLElement | null>;
  find: RefObject<HTMLInputElement | null>;
  known: ReadonlySet<string> | null;
  long: boolean;
  available: boolean;
  done: () => void;
  focusFree: (held: HTMLButtonElement | null) => boolean;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const removed = useRef<RemovedFocus | null>(null);
  const reset = () => {
    removed.current = null;
  };
  const retireFlat = (root: HTMLElement) => {
    const node = document.activeElement;
    const key = activityKey(node);
    if (key !== null && node instanceof HTMLButtonElement && root.contains(node)) {
      removed.current = { kind: "row", node, key };
    }
  };
  const attachButton = (element: HTMLButtonElement | null) => {
    button.current = element;
    if (!element) return;
    return () => {
      if (document.activeElement === element) removed.current = { kind: "pager", node: element };
      button.current = null;
    };
  };
  useEffect(() => {
    const moved = () => {
      removed.current = null;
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
      removed.current = null;
      done();
    };
    const handOff = () => {
      if (stopped) return;
      const active = document.activeElement;
      const prior = removed.current;
      const lost = active === document.body && prior && !prior.node.isConnected ? prior : null;
      const restore = long && lost?.kind === "row" && known.has(lost.key) ? lost.key : null;
      const pagerOwnsFocus =
        (active !== null && active === button.current) || lost?.kind === "pager";
      if (!restore && !pagerOwnsFocus) return finish();
      const rows = [
        ...root.querySelectorAll<HTMLButtonElement>("[data-list-key] > button:enabled"),
      ];
      const target = restore ?? root.dataset.earlierTarget;
      const firstNew = long ? undefined : rows.find((row) => !known.has(activityKey(row) ?? ""));
      const fallback = available ? button.current : ((long ? null : rows.at(-1)) ?? find.current);
      const destination = target
        ? rows.find((row) => activityKey(row) === target)
        : (firstNew ?? fallback);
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
  }, [available, done, find, focusFree, known, list, long]);
  return { attachButton, reset, retireFlat };
}
