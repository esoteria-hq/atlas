// Whether the main window is shown on screen (not hidden to tray or minimized), shared with
// TanStack Query's focusManager and animations so hidden windows stop polling and painting.
import { focusManager } from "@tanstack/react-query";
import { atom } from "nanostores";

/** Whether the main window is currently shown; defaults to true for startup, web, and tests. */
export const $windowShown = atom(true);

/** Updates window visibility from Electron's mainWindow.onShown/isShown and keeps TanStack Query's
 * focusManager in sync so background refetch intervals pause when the window is closed to tray. */
export function setWindowShown(shown: boolean): void {
  if ($windowShown.get() === shown) return;
  $windowShown.set(shown);
  focusManager.setFocused(shown ? undefined : false);
}
