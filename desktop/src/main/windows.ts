// The main window (old Atlas apps/desktop/src/main/app-window.ts): where the rep left it, else
// 1280x800 centred, the traffic lights inside the page's top bar, paper behind the first frame.
// Started at login it stays unshown until the user opens Atlas (tray, Dock, a second launch).
// Closing it hides it, so Dictate keeps working; the tray brings it back, and its page's timers keep
// running while hidden. Right click offers the edit and spelling items (`context-menu.ts`). Links in
// it open in the user's browser, never in the window (`window-guards.ts`, as for every window). A
// page whose process dies is reloaded (`renderer-recovery.ts`).
import type { NotificationTarget } from "../contract/generated";
import { app, autoUpdater, BrowserWindow, type WebContents } from "electron";
import { join } from "node:path";
import type { MainWindowPage, MenuCommand } from "../preload/bridge";
import { watchViewKeys } from "./view-keys";
import { serveContextMenu } from "./context-menu";
import { recoverRenderer, recoveryOnThisComputer } from "./renderer-recovery";
import { keepWindowBounds, savedPlace } from "./window-bounds";
import { PAPER } from "./paper";
import type { Event } from "../preload/edge";
import { alertsEdge } from "../preload/edges/alerts";
import { grantsEdge } from "../preload/edges/grants";
import { mainWindowEdge } from "../preload/edges/main-window";
import { menuEdge } from "../preload/edges/menu";
import { answer, tell, type Told } from "./answer";

let mainWindow: BrowserWindow | null = null;
let quitting = false;
let pendingPage: MainWindowPage | null = null;
/** The chat open in the main window, as it last said (`mainWindow.openChat`). */
let openChatSession: string | null = null;
/** A window that stands in for the main window: the could-not-start window (startup-window.ts). */
export interface StandIn {
  /** Whether it stands in now. */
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

/** The window's least size: the shell's narrowest layout. */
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
    // The lights sit centred on the 56px top bar's row, beside the rail's brand.
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    trafficLightPosition: { x: 18, y: 21 },
    // Paper, so no dark frame shows before the renderer paints.
    backgroundColor: PAPER,
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      // The page claims notifications on a timer; closed means hidden, and a throttled hidden
      // page would hold a card that needs the rep back.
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
  // The rail's brand moves aside for the traffic lights, which full screen takes away.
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
  // Keys pressed inside a view's sealed frame: Escape twice comes out, Cmd+K is the window's.
  watchViewKeys(win, { palette: () => sendMenuCommand("search") });
  recoverRenderer(win.webContents, {
    ...recoveryOnThisComputer("Atlas's window", "Atlas's window keeps closing unexpectedly."),
    held: () => standIn?.showing() ?? false,
  });

  // electron-vite sets this in dev so the renderer hot-reloads.
  const devUrl = process.env["ELECTRON_RENDERER_URL"];
  if (devUrl) void win.loadURL(devUrl);
  else void win.loadFile(join(__dirname, "../renderer/index.html"));
  mainWindow = win;
  openChatSession = null;
  return win;
}

/** A full-screen window has its own Space on a Mac, and hiding it there leaves a black Space
 * behind: leave full screen first (old Atlas apps/desktop/src/main/app-window.ts). */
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

/** Whether `win` is on screen: shown, and not minimised. */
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

/** Open the task conversation or its meeting page when the user taps its generic notification. */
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

/** Brings the main window forward and tells its page `value` on `channel`, as `sendToMainWindow`
 * does; false, telling nothing, when there is no main window or the could-not-start window stands
 * in for it, so the caller tells the user some other way. */
export function showAndTellMainWindow<F>(channel: Event<F>, ...value: Told<F>): boolean {
  if (standIn?.showing() || !mainWindow || mainWindow.isDestroyed()) return false;
  showMainWindow();
  sendToMainWindow(channel, ...value);
  return true;
}

/** Keep the last page request until the main renderer is ready to consume it. */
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

/** A menu bar command, for the main window brought forward (`menu.onCommand`). */
export function sendMenuCommand(command: MenuCommand): void {
  showMainWindow();
  if (mainWindow) tell(mainWindow.webContents, menuEdge.part.onCommand, command);
}

/** Whether an IPC message came from the main window. */
export function fromMainWindow(sender: WebContents): boolean {
  return sender === mainWindow?.webContents;
}

/** Bring the main window forward on Let Atlas back in; a window still loading finds the lost
 * permissions when it asks for them (`atlas:grants-lost`). */
export function showLostGrants(): void {
  showMainWindow();
  if (mainWindow) tell(mainWindow.webContents, grantsEdge.part.onLost);
}

/** window.atlas.mainWindow (preload/edges/main-window.ts), as the window asking is now. */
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
  });
}

/** The session of the chat open in the main window now, for what `from` did: none when `from`
 * isn't the main window's page (main itself, another window), no chat is open, or no window is. */
export function chatOf(from: WebContents | null): string | null {
  return from !== null && from === mainWindowPage() ? openChatSession : null;
}
