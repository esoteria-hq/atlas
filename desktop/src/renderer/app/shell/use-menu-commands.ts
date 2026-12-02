// The application menu's commands in the main window (Apple audit items 8 and 11, Akash
// 2026-10-14): main's menu sends Back (⌘[), Forward (⌘]), Search (⌘K), Fold the rail, Undo (⌘Z)
// and Redo (⇧⌘Z) through `window.atlas.menu`, and the window tells the Edit menu what Undo would
// take back. In a text field Undo and Redo are the field's own; elsewhere Undo takes the top of
// `store/undo.ts`. ⌘. is Escape inside a dialog or a drawer, as on every Mac. Without the menu
// bridge (a build before it), ⌘Z and ⇧⌘Z are read here instead, so they never fire twice.
import { useEffect, useRef } from "react";
import { $undo, runUndo, topUndo, undoMenuLabel } from "../../store/undo";
import type { Navigator } from "../../store/nav";
import { comeBackByKey } from "./keep-place";
import { GO_MENU } from "./nav";

export type MenuCommand = "back" | "forward" | "search" | "fold" | "undo" | "redo";

/** What the commands act on: the window's navigator, its ⌘K and its rail. */
export interface MenuShell {
  navigator: Navigator;
  search: () => void;
  fold: () => void;
  /** False under a takeover, which has no Back, search or rail. */
  enabled: boolean;
}

/** Whether the rep is typing in it: Undo and Redo there are the field's own. */
export function isEditable(el: Element | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
  if (!(el instanceof HTMLInputElement)) return false;
  const type = el.type;
  return !["button", "checkbox", "radio", "range", "color", "file", "submit", "reset"].includes(
    type,
  );
}

/** Undo or Redo: the field's own when the rep is in one, else the window's (Redo has none). */
export function undoOrRedo(which: "undo" | "redo"): void {
  if (isEditable(document.activeElement)) {
    if (typeof document.execCommand === "function") document.execCommand(which);
    return;
  }
  if (which === "undo") void runUndo();
}

/** One menu command, carried out on the window as it is now. */
export function runMenuCommand(cmd: MenuCommand, shell: MenuShell): void {
  if (cmd === "undo" || cmd === "redo") {
    undoOrRedo(cmd);
    return;
  }
  // A takeover (onboarding, Signed out) has no Back, search or rail.
  if (!shell.enabled) return;
  // Back and Forward are come-backs made with a key (Command-[, Command-]). A pick of the same item
  // from the menu bar by pointer sends the same command, and the page cannot tell them apart, so it
  // counts as the key too: the cost is a lit row after a rare menu-bar pick, and a shown focus is
  // never the unsafe side (DESIGN-ROUND-START-TILES 10.8 (a) 3). The swipe calls the same moves
  // without this, so it stays a come-back with no key.
  if (cmd === "back") comeBackByKey(shell.navigator.swipeBack);
  else if (cmd === "forward") comeBackByKey(shell.navigator.swipeForward);
  else if (cmd === "search") shell.search();
  else shell.fold();
}

/** Whether a dialog or drawer is open, which Escape (and so ⌘.) would close. */
const dialogOpen = () => document.querySelector('[role="dialog"], [role="alertdialog"]') !== null;

export function useMenuCommands(shell: MenuShell) {
  const now = useRef(shell);
  useEffect(() => {
    now.current = shell;
  });

  useEffect(() => {
    const menu = window.atlas?.menu;
    const tell = () => menu?.setUndo(undoMenuLabel(topUndo()), null);
    tell();
    // The View menu's pages and their keys come from the rail's own list (S3).
    menu?.setGo(GO_MENU);
    const stopUndo = $undo.listen(tell);
    const stopMenu = menu?.onCommand((cmd) => runMenuCommand(cmd, now.current));
    // R68: Back and Forward dim in the menu while the window has nowhere to go.
    const $nav = now.current.navigator.$nav;
    const tellNav = () => {
      const { history, forward } = $nav.get();
      menu?.setNav(history.length > 0, forward.length > 0);
    };
    tellNav();
    const stopNav = $nav.listen(tellNav);

    const onKey = (event: KeyboardEvent) => {
      if (event.isComposing || event.defaultPrevented) return;
      // ⌘. : Escape, inside a dialog or a drawer.
      if (event.metaKey && event.key === "." && dialogOpen()) {
        event.preventDefault();
        (document.activeElement ?? document.body).dispatchEvent(
          new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }),
        );
        return;
      }
      // The menu delivers ⌘Z when it exists; a text field keeps its own.
      if (menu || !(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "z") return;
      if (isEditable(document.activeElement)) return;
      event.preventDefault();
      undoOrRedo(event.shiftKey ? "redo" : "undo");
    };
    window.addEventListener("keydown", onKey);
    return () => {
      stopUndo();
      stopMenu?.();
      stopNav();
      window.removeEventListener("keydown", onKey);
    };
  }, []);
}
