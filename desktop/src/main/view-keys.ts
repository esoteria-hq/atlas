// Keys pressed inside a view's sealed frame (FIX-SPEC-R6 S31). The window cannot hear them, so
// main does, before the page gets them: the first Escape goes to the view untouched; a second
// within ESCAPE_TWICE_MS is not delivered, and the window is told to bring focus out to the
// view's card or pane, raised. Cmd+K is handed to the window (the command menu). Nothing else is
// handed on: never Cmd+Return, so a key meant for the view can never press a card's main key.
// Cmd+1 to Cmd+0 need nothing here: they are the application menu's, heard wherever focus is.
import type { BrowserWindow, Event, Input, WebFrameMain } from "electron";
import { isAppPage } from "./sealed-pages";
import { tell } from "./answer";
import { viewsEdge } from "../preload/edges/main-window";

export const ESCAPE_TWICE_MS = 700;

export interface ViewKeyHandlers {
  /** Whether focus is inside a view's sealed frame now. */
  insideView(): boolean;
  /** Bring focus out of the view, onto its card or pane. */
  out(): void;
  /** Open the command menu. */
  palette(): void;
  now(): number;
}

/** The handler for `before-input-event`: what main does with one key. */
export function viewKeys(
  handlers: ViewKeyHandlers,
): (event: Pick<Event, "preventDefault">, input: Input) => void {
  let lastEscape = -Infinity;
  return (event, input) => {
    if (input.type !== "keyDown" || !handlers.insideView()) {
      if (input.type === "keyDown") lastEscape = -Infinity;
      return;
    }
    if (input.key === "Escape" && !input.meta && !input.control && !input.alt) {
      const now = handlers.now();
      if (now - lastEscape <= ESCAPE_TWICE_MS) {
        lastEscape = -Infinity;
        event.preventDefault();
        handlers.out();
        return;
      }
      lastEscape = now;
      return;
    }
    lastEscape = -Infinity;
    if (
      (input.meta || input.control) &&
      !input.alt &&
      !input.shift &&
      input.key.toLowerCase() === "k"
    ) {
      event.preventDefault();
      handlers.palette();
    }
  };
}

/** A sealed view's frame: an MCP App's page below the window's own frame. A Canvas or a web page
 * Atlas made is sealed too, and keeps its own keys. */
export function isViewFrame(
  frame: Pick<WebFrameMain, "url" | "parent"> | null | undefined,
): boolean {
  return !!frame && frame.parent !== null && isAppPage(frame.url);
}

/** Watches the main window's keys for its views. */
export function watchViewKeys(win: BrowserWindow, { palette }: { palette: () => void }): void {
  win.webContents.on(
    "before-input-event",
    viewKeys({
      insideView: () => isViewFrame(win.webContents.focusedFrame),
      out: () => tell(win.webContents, viewsEdge.part.onOut),
      palette,
      now: () => Date.now(),
    }),
  );
}
