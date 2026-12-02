// Focus rings follow the keyboard (main-window.css). Chromium may call a focus "visible" after a
// click once any key was pressed (a shortcut such as ⌘⇧4, the window coming back to the front),
// which drew a ring around whatever the user last clicked. Tab, the arrows, Home and End make the
// window keyboard-led until the pointer is next pressed (REDESIGN-R5 3.3: arrow keys count as
// keyboard use). Typing in a field never does: there the arrows move the caret. Code turns the
// window keyboard-led only as it gives a focus the user is to see (`showFocus`): a come-back made
// with a key, or the month's move to another day by a key (Page Up and Down included, which walk
// nothing else); never at a key press, so nothing is ringed by accident. An area's day one puts
// focus in its box without the flag.
import { useEffect, useId, useSyncExternalStore } from "react";

/** The keys that walk the window, as Tab does. */
const WALKING_KEYS = new Set([
  "Tab",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
]);

/** A field the user types in, where the arrows are the caret's. */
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

/** Gives `target` focus as the keyboard would, shown: the window turns keyboard-led in the same
 * step, and the focus is visible though no key event reached the page (a menu accelerator). Used by
 * keep-place's come-back made with a key, and by the month as a key moves it to another day. */
export function showFocus(target: HTMLElement, root: HTMLElement = document.documentElement): void {
  root.dataset.keyboard = "";
  target.focus({ preventScroll: true, ...{ focusVisible: true } });
}

/** Which tile the pointer rests on and which holds focus, window-wide (8.3 H14). */
const tiles = { pointer: null as string | null, focus: null as string | null };
const heard = new Set<() => void>();
const told = () => {
  for (const listener of heard) listener();
};

/** The tiles' own moves, and the window's keyboard flag, heard live (A-KEYS-7 3a). */
function hearTiles(changed: () => void): () => void {
  heard.add(changed);
  const watch = new MutationObserver(changed);
  watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-keyboard"] });
  return () => {
    heard.delete(changed);
    watch.disconnect();
  };
}

/** Whether this tile is lit: one tile in the window at a time (H14). Keyboard-led with a tile
 * holding focus, that tile; otherwise the tile under the pointer. Spread `on` on the element the
 * pointer and focus land on. */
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
  // A tile that goes while lit gives the light up, so no stale id holds it.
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
