// What every Atlas window's page may do beyond itself: a page loaded in an Atlas window would get
// `window.atlas`, and the engine's token through it.
import { app, type Session, shell, type WebContents } from "electron";
import { isAppPage } from "./app-page";
import { isOutsideLink } from "./links";
import { SEALED_SCHEME } from "./sealed-pages";

/** Guard every window made from now on, as Electron makes its page. `server` is the engine's
 * address as client.json names it now. */
export function guardEveryWindow(server: () => string): void {
  app.on("web-contents-created", (_event, contents) => {
    keepNavigationInside(contents);
    allowOnlyTheMic(contents.session);
    limitSockets(contents.session, server);
  });
}

/** index.html lets the page open a socket to any host, since the user chooses the engine's address.
 * As the page loads, main narrows that to the engine `server` names and this computer's, where a
 * first launch sets one up while the page is open; a header's policy and the page's both hold. */
function limitSockets(session: Session, server: () => string): void {
  session.webRequest.onHeadersReceived((details, callback) => {
    if (details.resourceType !== "mainFrame" || !isAppPage(details.url)) {
      callback({});
      return;
    }
    const engine = socketOrigin(server());
    const sockets = ["'self'", ...(engine ? [engine] : []), "ws://127.0.0.1:*", "ws://localhost:*"];
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        "Content-Security-Policy": [`connect-src ${sockets.join(" ")}`],
      },
    });
  });
}

/** The ws: or wss: origin of the engine at the http: or https: address `server`. */
function socketOrigin(server: string): string | null {
  try {
    const url = new URL(server);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    const scheme = url.protocol === "https:" ? "wss:" : "ws:";
    // A CSP source can't name an IPv6 address, so an engine at one is allowed by its scheme alone.
    if (url.hostname.startsWith("[")) return scheme;
    return `${scheme}//${url.host}`;
  } catch {
    return null;
  }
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
