import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";

export type EarlierStop =
  { kind: "row"; key: string } | { kind: "fold"; key: string; shown: boolean };

const activityKey = (button: HTMLButtonElement) => button.parentElement?.dataset.listKey;

export function earlierStop(node: EventTarget | null): EarlierStop | null {
  if (!(node instanceof HTMLButtonElement)) return null;
  const fold = node.dataset.earlierFold;
  if (fold !== undefined) return { kind: "fold", key: fold, shown: node.ariaExpanded === "true" };
  const key = activityKey(node);
  return key === undefined ? null : { kind: "row", key };
}

type RemovedFocus =
  | { kind: "pager"; node: HTMLButtonElement; flat: boolean }
  | { kind: "stop"; node: HTMLButtonElement; stop: EarlierStop };

type Arrival = { kind: "handoff"; known: ReadonlySet<string> } | { kind: "pager" };

function reveal(destination: HTMLElement) {
  destination.scrollIntoView({ block: "nearest" });
}

export function useEarlierFocus({
  list,
  find,
  arrival,
  keepStop,
  view,
  long,
  available,
  done,
  focusFree,
}: {
  list: RefObject<HTMLElement | null>;
  find: RefObject<HTMLInputElement | null>;
  arrival: Arrival | null;
  keepStop: EarlierStop | null;
  view: string;
  long: boolean;
  available: boolean;
  done: () => void;
  focusFree: (held: HTMLButtonElement | null) => boolean;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const removed = useRef<RemovedFocus | null>(null);
  const readyList = useRef<HTMLElement | null>(null);
  const pendingReveal = useRef<{ root: HTMLElement; target: HTMLElement } | null>(null);
  const revealRestored = () => {
    const note = pendingReveal.current;
    if (!note || note.root !== readyList.current) return;
    pendingReveal.current = null;
    if (
      note.root === list.current &&
      note.target.isConnected &&
      document.activeElement === note.target
    )
      reveal(note.target);
  };
  const ready = (element: HTMLElement) => {
    const root = list.current;
    if (!root?.contains(element)) return;
    readyList.current = root;
    queueMicrotask(revealRestored);
  };
  const reset = () => {
    removed.current = null;
    pendingReveal.current = null;
  };
  const attachFlat = (root: HTMLElement) => {
    if (removed.current?.kind === "stop" && root.contains(removed.current.node)) reset();
  };
  const retireFlat = (root: HTMLElement) => {
    const node = document.activeElement;
    const stop = earlierStop(node);
    if (stop && node instanceof HTMLButtonElement && root.contains(node)) {
      removed.current = { kind: "stop", node, stop };
    }
  };
  const attachButton = (element: HTMLButtonElement | null) => {
    button.current = element;
    if (!element) return;
    if (removed.current?.node === element) reset();
    return () => {
      if (document.activeElement === element)
        removed.current = { kind: "pager", node: element, flat: !long };
      button.current = null;
    };
  };
  useEffect(() => {
    const moved = () => {
      removed.current = null;
      pendingReveal.current = null;
    };
    document.addEventListener("focusin", moved, true);
    return () => document.removeEventListener("focusin", moved, true);
  }, []);
  useLayoutEffect(
    () => () => {
      pendingReveal.current = null;
    },
    [view],
  );
  useLayoutEffect(() => {
    const root = list.current;
    if (!arrival || !root) return;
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
      const keepsPager = arrival.kind === "pager";
      if (keepsPager && !(long && available && lost?.kind === "pager" && lost.flat))
        return finish();
      if (keepsPager && button.current?.disabled) return finish();
      const stop = arrival.kind === "handoff" && long && lost?.kind === "stop" ? lost.stop : null;
      const restore =
        stop &&
        (stop.kind === "row"
          ? arrival.kind === "handoff" && arrival.known.has(stop.key)
          : keepStop?.kind === "fold" && keepStop.key === stop.key)
          ? stop
          : null;
      const pagerOwnsFocus =
        (active !== null && active === button.current) || lost?.kind === "pager";
      if (!restore && !pagerOwnsFocus) return finish();
      const rows = [
        ...root.querySelectorAll<HTMLButtonElement>("[data-list-key] > button:enabled"),
      ];
      const target = restore?.key ?? (keepsPager ? undefined : root.dataset.earlierTarget);
      const firstNew =
        !long && arrival.kind === "handoff"
          ? rows.find((row) => !arrival.known.has(activityKey(row) ?? ""))
          : undefined;
      const fallback = available ? button.current : ((long ? null : rows.at(-1)) ?? find.current);
      const destination =
        restore?.kind === "fold"
          ? [...root.querySelectorAll<HTMLButtonElement>("button[data-earlier-fold]:enabled")].find(
              (fold) => fold.dataset.earlierFold === restore.key,
            )
          : target
            ? rows.find((row) => activityKey(row) === target)
            : (firstNew ?? fallback);
      if (!destination) {
        if (!target && !available) finish();
        return;
      }
      if (destination !== active && focusFree(button.current)) {
        destination.focus({ preventScroll: true });
        if (restore?.kind === "fold" || keepsPager) {
          pendingReveal.current = { root, target: destination };
          revealRestored();
        } else reveal(destination);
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
  }, [arrival, available, done, find, focusFree, keepStop, list, long, revealRestored]);
  return { attachButton, attachFlat, reset, retireFlat, ready };
}
