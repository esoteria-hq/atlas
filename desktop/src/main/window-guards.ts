// What every Atlas window's page may do beyond itself: a page loaded in an Atlas window would get
// `window.atlas`, and the engine's token through it.
import { app, type Session, shell, type WebContents } from "electron";
import { isAppPage } from "./app-page";
import { isOutsideLink } from "./links";
import { SEALED_SCHEME } from "./sealed-pages";

/** Guard every window made from now on, as Electron makes its page. */
export function guardEveryWindow(): void {
  app.on("web-contents-created", (_event, contents) => {
    keepNavigationInside(contents);
    allowOnlyTheMic(contents.session);
  });
}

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
  contents.on("will-frame-navigate", (details) => {
    if (!details.isMainFrame && !details.url.startsWith(`${SEALED_SCHEME}:`))
      details.preventDefault();
  });
}

// Electron grants every permission unless told otherwise.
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
