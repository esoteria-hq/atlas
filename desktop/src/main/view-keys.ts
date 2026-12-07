// Keys pressed inside a view's sealed frame, which the window can't hear, so main does: Escape
// twice
// comes out, Cmd+K goes to the window, and nothing else is handed on.
import type { BrowserWindow, Event, Input, WebFrameMain } from "electron";
import { isAppPage } from "./sealed-pages";
import { tell } from "./answer";
import { viewsEdge } from "../preload/edges/main-window";

export const ESCAPE_TWICE_MS = 700;

export interface ViewKeyHandlers {
  insideView(): boolean;
  out(): void;
  palette(): void;
  now(): number;
}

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
