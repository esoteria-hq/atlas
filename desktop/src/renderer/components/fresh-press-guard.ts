// A key that acts takes only a fresh press
// (docs/adr/2026-11-12-a-key-that-acts-takes-only-a-fresh-press.md).
import { useEffect } from "react";

const PRESSABLE =
  'button, a[href], summary, [role="button"], [role="link"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], [role="option"], [role="tab"], [role="checkbox"], [role="radio"], [role="switch"], input[type="checkbox"], input[type="radio"], input[type="submit"], input[type="button"]';

const asElement = (target: EventTarget | null): Element | null =>
  target instanceof Element ? target : null;

const typesText = (element: Element | null) =>
  !!element &&
  (element instanceof HTMLTextAreaElement ||
    (element instanceof HTMLInputElement &&
      !/^(checkbox|radio|submit|button|reset|image|file|range|color)$/.test(element.type)) ||
    (element instanceof HTMLElement && element.isContentEditable));

const passes = (element: Element | null) => !!element?.closest("[data-keys-pass]");

const acts = (element: Element | null) => !!element?.closest(PRESSABLE);

const ACTS_ON_RETURN = "data-acts-on-return";

/** Spread on an element that acts on a plain Return itself, so a held Return there is refused as
 * on a button. */
export const actsOnReturn = { [ACTS_ON_RETURN]: "" } as const;

function returnActs(element: Element | null, event: KeyboardEvent): boolean {
  if (event.metaKey || event.ctrlKey) return true;
  const marked = !!element?.closest(`[${ACTS_ON_RETURN}]`);
  if (!typesText(element)) return acts(element) || marked;
  if (element instanceof HTMLInputElement) return true;
  return marked && !event.shiftKey;
}

const guarded = new WeakMap<Window, { count: number; remove: () => void }>();

/** Puts the fresh-press guard on `win`, in the capture phase so it hears every key first. Safe to
 * call more than once (counted); returns its removal. */
export function guardKeys(win: Window = window): () => void {
  const held = guarded.get(win);
  if (held) {
    held.count += 1;
    return () => release(win);
  }
  let spaceDownOn: Element | null = null;
  let returnDownOn: Element | null = null;

  const refuse = (event: KeyboardEvent) => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const target = asElement(event.target);
    if (event.isComposing || passes(target)) return;
    if (event.key === " " && !event.repeat) {
      spaceDownOn = target;
      return;
    }
    if (event.key === "Enter" && !event.repeat) {
      returnDownOn = target;
      return;
    }
    if (!event.repeat) return;
    if (event.key === "Enter" && (target !== returnDownOn || returnActs(target, event)))
      refuse(event);
    else if (event.key === " " && !typesText(target) && acts(target)) refuse(event);
  };

  const onKeyUp = (event: KeyboardEvent) => {
    if (event.key === "Enter") returnDownOn = null;
    if (event.key !== " ") return;
    const target = asElement(event.target);
    const downOn = spaceDownOn;
    spaceDownOn = null;
    if (passes(target) || typesText(target)) return;
    if (target !== downOn && acts(target)) {
      // The browser presses a key on Space's keyup; refuse only that, so a listener on the release
      // hears it.
      event.preventDefault();
    }
  };

  const onBlur = () => {
    spaceDownOn = null;
    returnDownOn = null;
  };

  win.addEventListener("keydown", onKeyDown, true);
  win.addEventListener("keyup", onKeyUp, true);
  win.addEventListener("blur", onBlur);
  guarded.set(win, {
    count: 1,
    remove: () => {
      win.removeEventListener("keydown", onKeyDown, true);
      win.removeEventListener("keyup", onKeyUp, true);
      win.removeEventListener("blur", onBlur);
    },
  });
  return () => release(win);
}

function release(win: Window) {
  const held = guarded.get(win);
  if (!held) return;
  held.count -= 1;
  if (held.count > 0) return;
  held.remove();
  guarded.delete(win);
}

/** Keeps the fresh-press guard active on `window` for the mounted tree. */
export function useGuardKeys(): void {
  useEffect(() => guardKeys(window), []);
}
