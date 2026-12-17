// The main window (old Atlas apps/desktop/src/main/app-window.ts): where the user left it, else
// 1280x800 centred. Closing it hides it, so Dictate keeps working.
import type { NotificationTarget } from "../contract/generated";
import { app, autoUpdater, BrowserWindow, type WebContents } from "electron";
import { join } from "node:path";
import type { MainWindowPage, MenuCommand } from "../preload/bridge";
import { watchViewKeys } from "./view-keys";
import { serveContextMenu } from "./context-menu";
import { recoverRenderer, recoveryOnThisComputer } from "./renderer-recovery";
import { keepWindowBounds, savedPlace } from "./window-bounds";
import { loadAtlasPage } from "./app-page";
import { mayOpenDevTools } from "./developer";
import { PAPER } from "./paper";
import type { Event } from "../preload/edge";
import { alertsEdge } from "../preload/edges/alerts";
import { grantsEdge } from "../preload/edges/grants";
import { mainWindowEdge } from "../preload/edges/main-window";
import { menuEdge } from "../preload/edges/menu";
import { answer, tell, type Told } from "./answer";

let mainWindow: BrowserWindow | null = null;
const chatWindows = new Map<string, BrowserWindow>();
let quitting = false;
let pendingPage: MainWindowPage | null = null;
let openChatSession: string | null = null;
type LongFrameListener = (detail: string, from: WebContents) => void;
const longFrameListeners = new Set<LongFrameListener>();
/** A window that stands in for the main window: the could-not-start window (startup-window.ts). */
export interface StandIn {
  showing(): boolean;
  bringForward(): void;
}

let standIn: StandIn | null = null;
app.on("before-quit", () => {
  quitting = true;
});
// Installing an update closes every window before before-quit: a window that hid instead would
// keep Atlas open, so the installer waits for a quit that never comes.
autoUpdater.on("before-quit-for-update", () => {
  quitting = true;
});

/** Restore the window's close-to-hide behavior when a quit was postponed. */
export function setQuitting(value: boolean): void {
  quitting = value;
}

/** While `stand.showing()`, opening the main window brings `stand` forward instead: a launch that
 * couldn't start shows its could-not-start window, never the broken main window. */
export function standInForMainWindow(stand: StandIn): void {
  standIn = stand;
}

const LEAST = { width: 840, height: 560 };

/** The main window, shown once its first frame is ready unless `shown` is false (Atlas started
 * at login, `open-at-login.ts`): then it waits until the user opens Atlas. */
export function createMainWindow({ shown = true }: { shown?: boolean } = {}): BrowserWindow {
  const place = savedPlace(LEAST);
  const win = new BrowserWindow({
    ...(place
      ? { x: place.x, y: place.y, width: place.width, height: place.height }
      : { width: 1280, height: 800, center: true }),
    minWidth: LEAST.width,
    minHeight: LEAST.height,
    show: false,
    title: "Atlas",
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    trafficLightPosition: { x: 18, y: 21 },
    // Paper, so no dark frame shows before the renderer paints.
    backgroundColor: PAPER,
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      // The developer tools would read the engine's token from the page.
      devTools: mayOpenDevTools(),
      // The page claims notifications on a timer, and closed means hidden: throttled, it would hold
      // them.
      backgroundThrottling: false,
    },
  });
  win.once("ready-to-show", () => {
    if (!shown || standIn?.showing()) return;
    if (place?.maximized) win.maximize();
    win.show();
    if (place?.fullScreen) win.setFullScreen(true);
  });
  keepWindowBounds(win, LEAST);
  win.on("close", (event) => {
    if (quitting) return;
    event.preventDefault();
    hide(win);
  });
  win.on("enter-full-screen", () => tell(win.webContents, mainWindowEdge.part.onFullScreen, true));
  win.on("leave-full-screen", () => tell(win.webContents, mainWindowEdge.part.onFullScreen, false));
  // The page's own visibility stays `visible` without background throttling: main says it.
  const tellShown = () => tell(win.webContents, mainWindowEdge.part.onShown, isShown(win));
  win.on("show", tellShown);
  win.on("hide", tellShown);
  win.on("minimize", tellShown);
  win.on("restore", tellShown);
  win.on("closed", () => {
    if (mainWindow === win) mainWindow = null;
  });
  serveContextMenu(win);
  watchViewKeys(win, { palette: () => sendMenuCommand("search") });
  recoverRenderer(win.webContents, {
    ...recoveryOnThisComputer("Atlas's window", "Atlas's window keeps closing unexpectedly."),
    held: () => standIn?.showing() ?? false,
  });

  void loadAtlasPage(win);
  mainWindow = win;
  openChatSession = null;
  return win;
}

// A full-screen window has its own Space on a Mac, and hiding it there leaves a black Space behind.
function hide(win: BrowserWindow): void {
  if (!win.isFullScreen()) {
    win.hide();
    return;
  }
  win.once("leave-full-screen", () => {
    if (!win.isDestroyed()) win.hide();
  });
  win.setFullScreen(false);
}

export function isShown(win: BrowserWindow): boolean {
  return win.isVisible() && !win.isMinimized();
}

/** Bring the main window forward, opening it again if it was ever destroyed. */
export function showMainWindow(): void {
  if (standIn?.showing()) {
    standIn.bringForward();
    return;
  }
  const win = mainWindow ?? createMainWindow();
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

/** Whether Atlas's own window has the focus: where a Compose press may work the page. */
export function mainWindowFocused(): boolean {
  return Boolean(mainWindow && !mainWindow.isDestroyed() && mainWindow.isFocused());
}

/** The main window's page while the window is open: what Compose hands words heard over it to. */
export function mainWindowPage(): WebContents | null {
  return mainWindow && !mainWindow.isDestroyed() ? mainWindow.webContents : null;
}

export function showTaskSession(target: NotificationTarget): void {
  showMainWindow();
  const win = mainWindow;
  if (!win) return;
  const send = () => tell(win.webContents, alertsEdge.part.onOpen, target);
  if (win.webContents.isLoading()) win.webContents.once("did-finish-load", send);
  else send();
}

/** Tells the main window's renderer a value on one of its edges' events, once it has loaded;
 * nothing when it is gone. */
export function sendToMainWindow<F>(channel: Event<F>, ...value: Told<F>): void {
  const win = mainWindow;
  if (!win) return;
  const send = () => tell(win.webContents, channel, ...value);
  if (win.webContents.isLoading()) win.webContents.once("did-finish-load", send);
  else send();
}

export function showMainPage(page: MainWindowPage): void {
  pendingPage = page;
  showMainWindow();
  if (mainWindow) tell(mainWindow.webContents, mainWindowEdge.part.onNavigate);
}

/** Only the main renderer can take and clear its last pending page request. */
export function takeMainNavigation(sender: WebContents): MainWindowPage | null {
  if (sender !== mainWindow?.webContents) return null;
  const page = pendingPage;
  pendingPage = null;
  return page;
}

export function sendMenuCommand(command: MenuCommand): void {
  showMainWindow();
  if (mainWindow) tell(mainWindow.webContents, menuEdge.part.onCommand, command);
}

export function fromMainWindow(sender: WebContents): boolean {
  return sender === mainWindow?.webContents;
}

function fromAtlasWindow(sender: WebContents): boolean {
  if (fromMainWindow(sender)) return true;
  for (const win of chatWindows.values()) {
    if (!win.isDestroyed() && win.webContents === sender) return true;
  }
  return false;
}

/** Open `sessionId` in a secondary Atlas window, or bring its existing pop-out window forward. */
export function openChatWindow(sessionId: string): BrowserWindow | null {
  const id = sessionId.trim();
  if (!id || id.length > 200) return null;
  const existing = chatWindows.get(id);
  if (existing && !existing.isDestroyed()) {
    if (existing.isMinimized()) existing.restore();
    existing.show();
    existing.focus();
    return existing;
  }
  const win = new BrowserWindow({
    width: 960,
    height: 740,
    minWidth: LEAST.width,
    minHeight: LEAST.height,
    show: false,
    title: "Atlas",
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    trafficLightPosition: { x: 18, y: 21 },
    backgroundColor: PAPER,
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      devTools: mayOpenDevTools(),
    },
  });
  win.once("ready-to-show", () => {
    if (!win.isDestroyed()) win.show();
  });
  win.on("closed", () => {
    if (chatWindows.get(id) === win) chatWindows.delete(id);
  });
  serveContextMenu(win);
  chatWindows.set(id, win);
  void loadAtlasPage(win, undefined, `section=session&id=${encodeURIComponent(id)}`);
  return win;
}

/** Bring the main window forward on Let Atlas back in; a window still loading finds the lost
 * permissions when it asks for them (`atlas:grants-lost`). */
export function showLostGrants(): void {
  showMainWindow();
  if (mainWindow) tell(mainWindow.webContents, grantsEdge.part.onLost);
}

export function answerMainWindow(): void {
  answer(mainWindowEdge, {
    isFullScreen: (event) => BrowserWindow.fromWebContents(event.sender)?.isFullScreen() ?? false,
    isShown: (event) => {
      const win = BrowserWindow.fromWebContents(event.sender);
      return win ? isShown(win) : false;
    },
    takeNavigation: (event) => takeMainNavigation(event.sender),
    openChat: (event, sessionId: unknown) => {
      if (!fromMainWindow(event.sender)) return;
      openChatSession = typeof sessionId === "string" && sessionId ? sessionId : null;
    },
    openChatWindow: (event, sessionId: unknown) => {
      if (!fromAtlasWindow(event.sender) || typeof sessionId !== "string") return;
      openChatWindow(sessionId);
    },
    longFrame: (event, detail: unknown) => {
      if (!fromMainWindow(event.sender) || typeof detail !== "string") return;
      const trimmed = detail.trim();
      if (!trimmed) return;
      for (const listener of longFrameListeners) listener(trimmed, event.sender);
    },
  });
}

/** Subscribes to sampled slow animation frame reports from the main window. */
export function onLongFrame(listener: LongFrameListener): () => void {
  longFrameListeners.add(listener);
  return () => {
    longFrameListeners.delete(listener);
  };
}

/** The session of the chat open in the main window now, for what `from` did: none when `from`
 * isn't the main window's page (main itself, another window), no chat is open, or no window is. */
export function chatOf(from: WebContents | null): string | null {
  return from !== null && from === mainWindowPage() ? openChatSession : null;
}
