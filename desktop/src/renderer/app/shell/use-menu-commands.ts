// The application menu's commands in the main window, and what the Edit menu's Undo would take
// back.
import { useEffect, useRef } from "react";
import type { MenuCommand } from "../../../preload/bridge";
import { onMac } from "../../lib/platform";
import { $undo, runUndo, topUndo, undoMenuLabel } from "../../store/undo";
import type { Navigator } from "../../store/nav";
import { comeBackByKey } from "./keep-place";
import { GO_MENU } from "./nav";

export type { MenuCommand };

export interface MenuShell {
  navigator: Navigator;
  search: () => void;
  fold: () => void;
  feedback?: () => void;
  enabled: boolean;
}

export function isEditable(el: Element | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
  if (!(el instanceof HTMLInputElement)) return false;
  const type = el.type;
  return !["button", "checkbox", "radio", "range", "color", "file", "submit", "reset"].includes(
    type,
  );
}

/** Undo or Redo: the field's own when the user is in one, else the window's (Redo has none). */
export function undoOrRedo(which: "undo" | "redo"): void {
  if (isEditable(document.activeElement)) {
    if (typeof document.execCommand === "function") document.execCommand(which);
    return;
  }
  if (which === "undo") void runUndo();
}

export function runMenuCommand(cmd: MenuCommand, shell: MenuShell): void {
  if (cmd === "undo" || cmd === "redo") {
    undoOrRedo(cmd);
    return;
  }
  if (!shell.enabled) return;
  if (cmd === "back") comeBackByKey(shell.navigator.swipeBack);
  else if (cmd === "forward") comeBackByKey(shell.navigator.swipeForward);
  else if (cmd === "search") shell.search();
  else if (cmd === "feedback") shell.feedback?.();
  else shell.fold();
}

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
    menu?.setGo(GO_MENU);
    const stopUndo = $undo.listen(tell);
    const stopMenu = menu?.onCommand((cmd) => runMenuCommand(cmd, now.current));
    const $nav = now.current.navigator.$nav;
    const tellNav = () => {
      const { history, forward } = $nav.get();
      menu?.setNav(history.length > 0, forward.length > 0);
    };
    tellNav();
    const stopNav = $nav.listen(tellNav);

    const onKey = (event: KeyboardEvent) => {
      if (event.isComposing || event.defaultPrevented) return;
      const mac = onMac();
      if ((mac ? event.metaKey : event.ctrlKey) && event.key === "." && dialogOpen()) {
        event.preventDefault();
        (document.activeElement ?? document.body).dispatchEvent(
          new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }),
        );
        return;
      }
      const lower = event.key.toLowerCase();
      if (!mac && event.ctrlKey && !event.metaKey && !event.altKey) {
        if (lower === "z" && !isEditable(document.activeElement)) {
          event.preventDefault();
          undoOrRedo(event.shiftKey ? "redo" : "undo");
          return;
        }
        if (!now.current.enabled) return;
        if (!event.shiftKey && event.key === ",") {
          event.preventDefault();
          now.current.navigator.go("settings");
          return;
        }
        if (!event.shiftKey && event.key === "[") {
          event.preventDefault();
          runMenuCommand("back", now.current);
          return;
        }
        if (!event.shiftKey && event.key === "]") {
          event.preventDefault();
          runMenuCommand("forward", now.current);
          return;
        }
        if (
          ((event.shiftKey && lower === "s") || (!event.shiftKey && lower === "b")) &&
          !isEditable(document.activeElement)
        ) {
          event.preventDefault();
          runMenuCommand("fold", now.current);
          return;
        }
        if (!event.shiftKey && /^[0-9]$/.test(event.key)) {
          const item = GO_MENU.find((each) => each.key === event.key);
          if (item) {
            event.preventDefault();
            now.current.navigator.go(item.page);
            return;
          }
        }
        return;
      }
      if (menu || !(event.metaKey || event.ctrlKey) || lower !== "z") return;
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
