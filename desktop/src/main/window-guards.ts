// What every Atlas window's page may do beyond itself (the main window, the capsule, the ring and
// any window to come): it never opens another window or navigates away, web and mail links going
// to the user's browser instead; a frame holds only a sealed page; and of the browser's
// permissions it gets only the microphone (and writing the clipboard, for Copy link), only for
// Atlas's own page. A page loaded in an Atlas window would get `window.atlas`, and the engine's
// token through it.
import { app, type Session, shell, type WebContents } from "electron";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { isOutsideLink } from "./links";
import { SEALED_SCHEME } from "./sealed-pages";

/** The renderer's page as main loads it from the package (`loadFile`). */
const RENDERER_PAGE = pathToFileURL(join(__dirname, "../renderer/index.html")).href;

/** Guard every window made from now on, as Electron makes its page. */
export function guardEveryWindow(): void {
  app.on("web-contents-created", (_event, contents) => {
    keepNavigationInside(contents);
    allowOnlyTheMic(contents.session);
  });
}

/** Atlas's own page: the renderer's index.html, or in development electron-vite's dev server. */
function isAppPage(url: string): boolean {
  const page = parsed(url);
  if (!page) return false;
  const devUrl = process.env["ELECTRON_RENDERER_URL"];
  if (devUrl) return page.origin !== "null" && page.origin === parsed(devUrl)?.origin;
  page.hash = "";
  page.search = "";
  return page.href === RENDERER_PAGE;
}

const parsed = (url: string): URL | null => {
  try {
    return new URL(url);
  } catch {
    return null;
  }
};

/**
 * Replies render links from wherever the model got them. A page loaded in an Atlas window
 * would get `window.atlas`, so the window never navigates or opens another; web and mail links
 * go to the user's browser instead.
 */
function keepNavigationInside(contents: WebContents): void {
  const openOutside = (url: string) => {
    if (isOutsideLink(url)) void shell.openExternal(url);
  };
  contents.setWindowOpenHandler(({ url }) => {
    openOutside(url);
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    event.preventDefault();
    openOutside(url);
  });
  // A frame holds only a sealed page: it never navigates anywhere else.
  contents.on("will-frame-navigate", (details) => {
    if (!details.isMainFrame && !details.url.startsWith(`${SEALED_SCHEME}:`))
      details.preventDefault();
  });
}

/** Electron grants every permission unless told otherwise: Atlas's own page gets the microphone
 * (Dictate, Compose, meetings) and Copy link's clipboard write; nothing else, and no other page
 * anything. */
function allowOnlyTheMic(session: Session): void {
  session.setPermissionRequestHandler((_contents, permission, callback, details) => {
    const types = "mediaTypes" in details ? (details.mediaTypes ?? []) : [];
    const theMic = types.length > 0 && types.every((type) => type === "audio");
    callback(isAppPage(details.requestingUrl) && allowed(permission, theMic));
  });
  session.setPermissionCheckHandler((_contents, permission, _origin, details) => {
    const theMic = details.mediaType === "audio";
    return isAppPage(details.requestingUrl ?? "") && allowed(permission, theMic);
  });
}

const allowed = (permission: string, theMic: boolean): boolean =>
  (permission === "media" && theMic) || permission === "clipboard-sanitized-write";
