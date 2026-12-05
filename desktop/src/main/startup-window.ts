// The could-not-start window: a small window over a data: page with no preload and no script, so it
// shows whatever broke in the renderer's bundle.
import { app, BrowserWindow, clipboard, nativeTheme, shell } from "electron";
import { answer } from "./answer";
import { mainWindowEdge } from "../preload/edges/main-window";
import { INK, PAPER } from "./paper";
import { startupGuard, type StartupGuard } from "./startup-recovery";
import { installerLink, packagedFeed, startups } from "./startups";
import { installedStamp } from "./update-runtime";
import { standInForMainWindow } from "./windows";

export interface StartupOnThisComputer extends StartupGuard {
  /** Watches the main window's page until the launch started or failed. */
  watch(win: BrowserWindow): void;
}

/** Made before Electron is ready; its window opens only once the start failed, after ready. */
export function guardStartup(): StartupOnThisComputer {
  let main: BrowserWindow | null = null;
  let recovery: BrowserWindow | null = null;
  let loaded = "";
  const feed = readFeed();
  const show = (html: string) => {
    let win = recovery;
    const fresh = !win || win.isDestroyed();
    if (!win || win.isDestroyed()) recovery = win = recoveryWindow(guard);
    if (fresh || html !== loaded) {
      loaded = html;
      void win.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
      return;
    }
    win.show();
    win.focus();
  };
  const guard = startupGuard({
    version: app.getVersion(),
    build: installedStamp()?.commit ?? null,
    about: about(),
    startups: startups(),
    download: (build) =>
      installerLink({ build, feed, platform: process.platform, arch: process.arch }),
    show,
    hideMain: () => {
      if (main && !main.isDestroyed()) main.hide();
    },
    copy: (text) => clipboard.writeText(text),
    open: (url) => void shell.openExternal(url),
    quit: () => app.quit(),
    log: (line) => console.warn(line),
  });
  standInForMainWindow({ showing: guard.failed, bringForward: guard.showAgain });
  app.once("before-quit", guard.stop);
  return {
    ...guard,
    threw: (error) => {
      guard.threw(error);
      app.on("activate", guard.showAgain);
      app.on("second-instance", guard.showAgain);
    },
    watch: (win) => {
      main = win;
      guard.opened();
      answer(mainWindowEdge, {
        started: (event) => {
          if (!win.isDestroyed() && event.sender === win.webContents) guard.mounted();
        },
      });
      win.webContents.on("did-fail-load", (_event, code, description, url, mainFrame) =>
        guard.loadFailed({ code, description, url, mainFrame }),
      );
      win.webContents.on("render-process-gone", (_event, details) => guard.gone(details));
    },
  };
}

function recoveryWindow(guard: StartupGuard): BrowserWindow {
  const win = new BrowserWindow({
    width: 560,
    height: 480,
    minWidth: 420,
    minHeight: 380,
    show: false,
    title: "Atlas couldn't start",
    backgroundColor: nativeTheme.shouldUseDarkColors ? INK : PAPER,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      javascript: false,
    },
  });
  win.webContents.on("will-navigate", (_event, url) => {
    void guard.act(url).catch((error: unknown) => {
      console.error(`[startup] the could-not-start window's key failed: ${String(error)}`);
    });
  });
  win.once("ready-to-show", () => {
    win.show();
    win.focus();
  });
  return win;
}

function readFeed(): string | null {
  return app.isPackaged ? packagedFeed() : null;
}

function about(): string {
  const system =
    process.platform === "darwin"
      ? "macOS"
      : process.platform === "win32"
        ? "Windows"
        : process.platform;
  const { electron, chrome } = process.versions;
  return `Electron ${electron}, Chrome ${chrome}, ${system} ${process.getSystemVersion()} (${process.platform} ${process.arch})`;
}
