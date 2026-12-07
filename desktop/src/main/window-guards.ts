// What every Atlas window's page may do beyond itself: a page loaded in an Atlas window would get
// `window.atlas`, and the engine's token through it.
import { app, type Session, shell, type WebContents } from "electron";
import { isAtlasPage } from "./app-page";
import { isOutsideLink } from "./links";
import { SEALED_SCHEME } from "./sealed-pages";

/** This computer's names, which a first launch's engine answers at. */
const THIS_COMPUTER = ["127.0.0.1", "localhost"];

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
 * first launch sets one up while the page is open; a header's policy and the page's both hold. A
 * policy can't name an IPv6 address, so main also refuses each socket the page opens to any other
 * host, which holds an engine at one as tightly as the rest. */
function limitSockets(session: Session, server: () => string): void {
  session.webRequest.onHeadersReceived((details, callback) => {
    if (details.resourceType !== "mainFrame" || !isAtlasPage(details.url)) {
      callback({});
      return;
    }
    const engine = engineSocket(server());
    // A CSP source can't name an IPv6 address, so an engine at one is allowed by its scheme alone.
    const named = engine && (engine.hostname.startsWith("[") ? engine.protocol : engine.origin);
    const sockets = [
      "'self'",
      ...(named ? [named] : []),
      ...THIS_COMPUTER.map((host) => `ws://${host}:*`),
    ];
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        "Content-Security-Policy": [`connect-src ${sockets.join(" ")}`],
      },
    });
  });
  // A request whose frame is gone counts as the page's.
  session.webRequest.onBeforeRequest({ urls: ["ws://*/*", "wss://*/*"] }, (details, callback) => {
    const from = details.frame?.url;
    const mine = from === undefined || isAtlasPage(from);
    callback({ cancel: mine && !reachable(details.url, server()) });
  });
}

/** The ws: or wss: address of the engine at the http: or https: address `server`. */
function engineSocket(server: string): URL | null {
  const url = URL.parse(server);
  if (url?.protocol !== "http:" && url?.protocol !== "https:") return null;
  return URL.parse(`${url.protocol === "https:" ? "wss:" : "ws:"}//${url.host}`);
}

/** Whether Atlas's page may open a socket to `url`: the engine `server` names, or this
 * computer's. */
function reachable(url: string, server: string): boolean {
  const socket = URL.parse(url);
  if (!socket) return false;
  return socket.origin === engineSocket(server)?.origin || THIS_COMPUTER.includes(socket.hostname);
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
    callback(isAtlasPage(details.requestingUrl) && allowed(permission, theMic));
  });
  session.setPermissionCheckHandler((_contents, permission, _origin, details) => {
    const theMic = details.mediaType === "audio";
    return isAtlasPage(details.requestingUrl ?? "") && allowed(permission, theMic);
  });
}

const allowed = (permission: string, theMic: boolean): boolean =>
  (permission === "media" && theMic) || permission === "clipboard-sanitized-write";
