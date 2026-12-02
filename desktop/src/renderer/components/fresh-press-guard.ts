// A key that acts takes only a fresh press: a held Return's or Space's repeats (the system's key
// repeat, `event.repeat`) never press a key, submit a form or make a field act, and a Space let go
// on a key it did not go down on presses nothing. One guard per page, put on its window by the
// main window, the pill (Capsule) and a Canvas (canvas/runtime.tsx), covers every key, link, form
// and field drawn there; `tests/renderer/fresh-press-guard-inventory.test.ts` holds that list
// (docs/adr/2026-11-12-a-key-that-acts-takes-only-a-fresh-press.md).
//
// It listens on the page's window in the capture phase, so it hears every key before React's root
// listener and before any node's own listener (the window is the first stop of every key event).
// A refused keydown has its default prevented (no native click, no implicit form submit) and goes
// no further (no React onKeyDown, no Radix menu item, no node listener).
//
// Refused, only where the key acts:
// - a held Return on a control that acts (`PRESSABLE`: a button, a link, a menu item, an option, a
//   switch, a checkbox and the rest) or on an element marked `[data-acts-on-return]` (a draft's
//   words that open its editor on Return);
// - a held Return in a one-line field (it never types there: it submits its form or the field acts
//   on it), and in a multi-line field marked `[data-acts-on-return]` that sends on Return
//   (PromptField: the chat composer and the boxes like it; the meeting write-up's box), where
//   Shift+Return still types new lines;
// - a held ⌘ or Ctrl+Return anywhere (it never types; where it does anything, it sends);
// - a held Return's repeats landing anywhere but where it went down (on what its press opened);
// - a held Space on a control that acts.
// Everything else passes: every other key, a held Return or Shift+Return where it types new lines
// (a text area, a document), a held Space anywhere but on a control that acts (it types in a field,
// pages a scroll area, moves a slider), anything inside `[data-keys-pass]` (the Screen taken over,
// which forwards every key, held ones too, to the cloud computer by design) and a key whose input
// method is composing.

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

/** Whether a held Return acts on `element` (else it types new lines, or does nothing). */
function returnActs(element: Element | null, event: KeyboardEvent): boolean {
  // ⌘ or Ctrl+Return never types: where it does anything, it sends (a draft's ⌘Return).
  if (event.metaKey || event.ctrlKey) return true;
  const marked = !!element?.closest("[data-acts-on-return]");
  if (!typesText(element)) return acts(element) || marked;
  if (element instanceof HTMLInputElement) return true;
  // Shift+Return types a new line even where Return sends.
  return marked && !event.shiftKey;
}

const guarded = new WeakMap<Window, { count: number; remove: () => void }>();

/** Puts the fresh-press guard on `win`. Safe to call more than once (counted); returns its
 * removal. */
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
    // F6: no other listener hears a refused repeat, not even another one on the window in the
    // capture phase (the guard is installed first on each page, so it hears every key first).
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
    // A Return held from where it went down (a row, a key) into what its press opened (an editor,
    // a chat's composer) types and sends nothing there.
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
      // A Space that went down elsewhere (on the row that opened a card) and is let go on a key:
      // the browser would press the key on this keyup. Only its default is refused, so a window
      // listener waiting on the Space's release (hold-to-talk) still hears it.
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
