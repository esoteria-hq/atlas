// Atlas's own page, the one its main window and capsule show: the renderer's index.html in the
// package, or in development electron-vite's dev server. A page loaded as Atlas's gets
// `window.atlas`, the engine's token through it, and the microphone, so a packaged Atlas never
// takes its page's address from the environment.
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { app, type BrowserWindow } from "electron";

const PACKAGED_PAGE = join(__dirname, "../renderer/index.html");
const PACKAGED_URL = pathToFileURL(PACKAGED_PAGE).href;

/** electron-vite's dev server, named in ELECTRON_RENDERER_URL; none in a packaged Atlas. */
function devServer(): string | null {
  if (app.isPackaged) return null;
  return process.env["ELECTRON_RENDERER_URL"] || null;
}

/** Loads Atlas's page into `window`, at `hash` when given (the capsule's). */
export function loadAppPage(window: BrowserWindow, hash?: string): Promise<void> {
  const dev = devServer();
  if (dev) return window.loadURL(hash ? `${dev}#${hash}` : dev);
  return window.loadFile(PACKAGED_PAGE, hash ? { hash } : undefined);
}

/** Whether `url` is Atlas's own page, at any hash. */
export function isAppPage(url: string): boolean {
  const page = parsed(url);
  if (!page) return false;
  const dev = devServer();
  if (dev) return page.origin !== "null" && page.origin === parsed(dev)?.origin;
  page.hash = "";
  page.search = "";
  return page.href === PACKAGED_URL;
}

const parsed = (url: string): URL | null => {
  try {
    return new URL(url);
  } catch {
    return null;
  }
};
