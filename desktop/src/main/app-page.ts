// Atlas's own page, the one its main window and capsule show: the renderer's index.html in the
// package, or in development electron-vite's dev server. A page loaded as Atlas's gets
// `window.atlas`, the engine's token through it, and the microphone, so a packaged Atlas never
// takes its page's address from the environment.
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { app, type BrowserWindow } from "electron";

const PACKAGED_PAGE = join(__dirname, "../renderer/index.html");

/** electron-vite's dev server, named in ELECTRON_RENDERER_URL; none in a packaged Atlas. */
function devServer(): string | null {
  if (app.isPackaged) return null;
  return process.env["ELECTRON_RENDERER_URL"] || null;
}

/** Loads Atlas's page into `window`, at `hash` and `search` when given. Electron's loadFile
 * leaves a % in the folder's name unencoded, an address no decoder reads back, so the page's
 * address is encoded here. */
export function loadAtlasPage(
  window: BrowserWindow,
  hash?: string,
  search?: string,
): Promise<void> {
  const dev = devServer();
  if (dev) {
    const page = new URL(dev);
    if (search) page.search = search;
    if (hash) page.hash = hash;
    return window.loadURL(page.href);
  }
  const page = pathToFileURL(PACKAGED_PAGE);
  if (search) page.search = search;
  if (hash) page.hash = hash;
  return window.loadURL(page.href);
}

/** Whether `url` is Atlas's own page, at any hash: the file it names, however the address encodes
 * it. */
export function isAtlasPage(url: string): boolean {
  const page = URL.parse(url);
  if (!page) return false;
  const dev = devServer();
  if (dev) return page.origin !== "null" && page.origin === URL.parse(dev)?.origin;
  if (page.protocol !== "file:") return false;
  page.hash = "";
  page.search = "";
  try {
    return fileURLToPath(page) === PACKAGED_PAGE;
  } catch {
    return false;
  }
}
