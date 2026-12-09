// Focus rings follow the keyboard; Chromium's :focus-visible can ring a clicked element after any
// key.
import { useEffect, useId, useSyncExternalStore } from "react";

const WALKING_KEYS = new Set([
  "Tab",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
]);

function typingIn(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  return target.matches(
    "input, textarea, select, [contenteditable]:not([contenteditable='false'])",
  );
}

export function ringsFollowTab(root: HTMLElement = document.documentElement): () => void {
  const keys = (event: KeyboardEvent) => {
    if (!WALKING_KEYS.has(event.key)) return;
    if (event.key !== "Tab" && typingIn(event.target)) return;
    root.dataset.keyboard = "";
  };
  const pointer = () => {
    delete root.dataset.keyboard;
  };
  window.addEventListener("keydown", keys, true);
  window.addEventListener("pointerdown", pointer, true);
  return () => {
    window.removeEventListener("keydown", keys, true);
    window.removeEventListener("pointerdown", pointer, true);
    delete root.dataset.keyboard;
  };
}

/** Gives `target` focus as the keyboard would, shown though no key event reached the page. */
export function showFocus(target: HTMLElement, root: HTMLElement = document.documentElement): void {
  root.dataset.keyboard = "";
  target.focus({ preventScroll: true, ...{ focusVisible: true } });
}

const tiles = { pointer: null as string | null, focus: null as string | null };
const heard = new Set<() => void>();
const told = () => {
  for (const listener of heard) listener();
};

function hearTiles(changed: () => void): () => void {
  heard.add(changed);
  const watch = new MutationObserver(changed);
  watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-keyboard"] });
  return () => {
    heard.delete(changed);
    watch.disconnect();
  };
}

/** Whether this tile is lit, one per window: the focused one while keyboard-led, else the one under
 * the pointer. Spread `on` on the element the pointer and focus land on. */
export function useTileLit(): {
  lit: boolean;
  on: {
    onPointerEnter: () => void;
    onPointerLeave: () => void;
    onFocus: () => void;
    onBlur: () => void;
  };
} {
  const id = useId();
  const lit = useSyncExternalStore(
    hearTiles,
    () => {
      const keyboardLed = document.documentElement.dataset.keyboard !== undefined;
      return keyboardLed && tiles.focus !== null ? tiles.focus === id : tiles.pointer === id;
    },
    () => false,
  );
  useEffect(
    () => () => {
      if (tiles.pointer === id) tiles.pointer = null;
      if (tiles.focus === id) tiles.focus = null;
      told();
    },
    [id],
  );
  const set = (which: "pointer" | "focus", on: boolean) => {
    if (on) tiles[which] = id;
    else if (tiles[which] === id) tiles[which] = null;
    else return;
    told();
  };
  return {
    lit,
    on: {
      onPointerEnter: () => set("pointer", true),
      onPointerLeave: () => set("pointer", false),
      onFocus: () => set("focus", true),
      onBlur: () => set("focus", false),
    },
  };
}

/** Tracks keyboard vs pointer navigation on the document root while mounted. */
export function useRingsFollowTab(): void {
  useEffect(() => ringsFollowTab(), []);
}
