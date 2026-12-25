// Electron IPC registration for window.atlas.codeBrowser embedded Chromium previews.
import { BrowserWindow, WebContentsView, type Session, type WebContents } from "electron";
import { codeBrowserEdge } from "../../preload/edges/code-browser";
import { answer, tell } from "../answer";
import {
  CodeBrowserManager,
  type CodeBrowserHostWindow,
  type CodeBrowserSessionPort,
  type CodeBrowserViewPort,
  type CodeBrowserWebContentsPort,
} from "./manager";

interface CodeBrowserRuntime {
  /** Synchronously tears down every live preview WebContentsView on app quit. */
  destroyAllNow(): void;
}

function adaptSession(session: Session): CodeBrowserSessionPort {
  return {
    webRequest: {
      onCompleted: (listener) => session.webRequest.onCompleted(listener),
      onErrorOccurred: (listener) => session.webRequest.onErrorOccurred(listener),
    },
    setPermissionRequestHandler: (handler) => session.setPermissionRequestHandler(handler),
    setPermissionCheckHandler: (handler) => session.setPermissionCheckHandler(handler),
  };
}

function adaptWebContents(
  wc: WebContents,
  sessions: WeakMap<Session, CodeBrowserSessionPort>,
): CodeBrowserWebContentsPort {
  let sessionPort = sessions.get(wc.session);
  if (!sessionPort) {
    sessionPort = adaptSession(wc.session);
    sessions.set(wc.session, sessionPort);
  }
  const emitter: {
    on(event: string, listener: (...args: unknown[]) => void): unknown;
    removeAllListeners(event?: string): unknown;
  } = wc;
  return {
    id: wc.id,
    session: sessionPort,
    isDestroyed: () => wc.isDestroyed(),
    getURL: () => wc.getURL(),
    getTitle: () => wc.getTitle(),
    loadURL: (url) => wc.loadURL(url),
    reload: () => wc.reload(),
    isDevToolsOpened: () => wc.isDevToolsOpened(),
    openDevTools: (options) => wc.openDevTools(options),
    closeDevTools: () => wc.closeDevTools(),
    capturePage: () => wc.capturePage(),
    setWindowOpenHandler: (handler) => wc.setWindowOpenHandler(handler),
    on: (event, listener) => emitter.on(event, listener),
    removeAllListeners: (event) => emitter.removeAllListeners(event),
    close: () => wc.close(),
  };
}

/** Registers main-process IPC handlers for Atlas Code's embedded browser previews. */
export function answerCodeBrowser(): CodeBrowserRuntime {
  const owners = new Map<number, WebContents>();
  const watched = new Set<number>();
  const nativeViews = new WeakMap<CodeBrowserViewPort, WebContentsView>();
  const adaptedSessions = new WeakMap<Session, CodeBrowserSessionPort>();

  const manager = new CodeBrowserManager({
    hostWindowFor: (ownerId): CodeBrowserHostWindow | null => {
      const contents = owners.get(ownerId);
      if (!contents || contents.isDestroyed()) return null;
      const win = BrowserWindow.fromWebContents(contents);
      if (!win || win.isDestroyed()) return null;
      return {
        isDestroyed: () => win.isDestroyed(),
        contentView: {
          addChildView: (view) => {
            const native = nativeViews.get(view);
            if (native) win.contentView.addChildView(native);
          },
          removeChildView: (view) => {
            const native = nativeViews.get(view);
            if (native) win.contentView.removeChildView(native);
          },
        },
      };
    },
    createView: (webPreferences): CodeBrowserViewPort => {
      const native = new WebContentsView({ webPreferences });
      const port: CodeBrowserViewPort = {
        webContents: adaptWebContents(native.webContents, adaptedSessions),
        setBounds: (bounds) => native.setBounds(bounds),
        setVisible: (visible) => native.setVisible(visible),
      };
      nativeViews.set(port, native);
      return port;
    },
    onEvent: (ownerId, event) => {
      const contents = owners.get(ownerId);
      if (contents && !contents.isDestroyed()) {
        tell(contents, codeBrowserEdge.part.onEvent, event);
      }
    },
  });

  const watchOwner = (contents: WebContents) => {
    const id = contents.id;
    owners.set(id, contents);
    if (watched.has(id)) return;
    watched.add(id);
    contents.once("destroyed", () => {
      owners.delete(id);
      watched.delete(id);
      void manager.destroyOwner(id);
    });
    contents.on("render-process-gone", () => {
      void manager.destroyOwner(id);
    });
    contents.on("did-start-navigation", (_event, _url, isInPlace, isMainFrame) => {
      if (isMainFrame && !isInPlace) {
        void manager.destroyOwner(id);
      }
    });
  };

  answer(codeBrowserEdge, {
    attach: (event, params) => {
      watchOwner(event.sender);
      return manager.attach(event.sender.id, params);
    },
    navigate: (event, viewId, url) => manager.navigate(event.sender.id, viewId, url),
    reload: (event, viewId) => {
      manager.reload(event.sender.id, viewId);
    },
    setBounds: (event, viewId, bounds) => {
      manager.setBounds(event.sender.id, viewId, bounds);
    },
    hide: (event, viewId) => {
      manager.hide(event.sender.id, viewId);
    },
    destroy: (event, viewId) => manager.destroy(event.sender.id, viewId),
    openDevTools: (event, viewId) => manager.openDevTools(event.sender.id, viewId),
    captureScreenshot: (event, viewId) => manager.captureScreenshot(event.sender.id, viewId),
  });

  return {
    destroyAllNow: () => manager.destroyAllNow(),
  };
}
