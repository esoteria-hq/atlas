// The Mac's menu bar and Dock (HIG the-menu-bar, dock-menus): Atlas's app menu with Settings…,
// Edit with the app's own Undo and Redo, View with the rail's pages, Back and Forward, the tray's
// voice and meeting items under Atlas, Window and Help (Send logs to Esoteria). Reload and the developer tools show only
// in developer mode. The Dock's menu has what needs the user, then the voice and meeting items; its
// badge the rail's count of what needs the user now. A Linux window has no menu bar at all.
import { app, Menu, type MenuItemConstructorOptions, type WebContents } from "electron";
import { answer } from "./answer";
import type { Channel } from "../preload/edge";
import { dockEdge, menuEdge } from "../preload/edges/menu";
import { quietWhileOpen } from "./menu-quiet";
import { isRecord } from "../shared/narrow";
import {
  FIXED_GO,
  type GoItem,
  type GoPage,
  isGoPage,
  type MainWindowPage,
  type MenuCommand,
} from "../preload/bridge";

/** A Go item's menu id: `view-` and its page (Needs you keeps `view-needs`). */
export const goItemId = (page: GoPage) => `view-${page === "approvals" ? "needs" : page}`;

/** At most this many Go items: the ten digit keys. */
const MOST_GO = 10;

/** The Go list the window gave (`menu.setGo`), as far as it is well formed: each a page the Go
 * keys may open, a short label and one digit key, no key twice; anything else is left out. */
export function goItems(given: unknown): GoItem[] {
  if (!Array.isArray(given)) return [];
  const items: GoItem[] = [];
  for (const each of given.slice(0, MOST_GO)) {
    if (!isRecord(each)) continue;
    const { page, label, key } = each;
    if (!isGoPage(page)) continue;
    if (typeof label !== "string" || !label.trim() || label.length > 40) continue;
    if (typeof key !== "string" || !/^[0-9]$/.test(key)) continue;
    if (items.some((item) => item.key === key)) continue;
    items.push({ page, label, key });
  }
  return items;
}

export interface AppMenuState {
  /** The name of what the app's Undo would undo now ("Disconnect Gmail"); null for typing's. */
  undo: string | null;
  redo: string | null;
  developer: boolean;
  /** Whether the window has somewhere to go Back and Forward to (R68): the items dim when not. */
  back: boolean;
  forward: boolean;
  /** The tray's voice and meeting items as they stand (`tray.ts` `voiceItems`). */
  voice: MenuItemConstructorOptions[];
  /** The rail's pages with their fixed digit keys, as the window gave them (S3); until it has,
   * the pages that do not depend on the areas (`FIXED_GO`, R199). */
  go: readonly GoItem[];
}

export interface AppMenuPorts {
  open(page: MainWindowPage): void;
  command(command: MenuCommand): void;
  /** Help, Send logs to Esoteria: sends the desktop's log and tells the user how it went. */
  sendLogs(): void;
}

/** The menu bar as a template: what it says depends only on `state`. */
export function appMenuTemplate(
  state: AppMenuState,
  ports: AppMenuPorts,
): MenuItemConstructorOptions[] {
  return [
    {
      role: "appMenu",
      submenu: [
        { role: "about" },
        { type: "separator" },
        {
          id: "app-settings",
          label: "Settings…",
          accelerator: "CmdOrCtrl+,",
          click: () => ports.open("settings"),
        },
        { type: "separator" },
        { role: "services" },
        { type: "separator" },
        { role: "hide" },
        { role: "hideOthers" },
        { role: "unhide" },
        { type: "separator" },
        { role: "quit" },
      ],
    },
    {
      label: "Edit",
      submenu: [
        undoItem("Undo", state.undo, "CmdOrCtrl+Z", ports),
        undoItem("Redo", state.redo, "Shift+CmdOrCtrl+Z", ports),
        { type: "separator" },
        { role: "cut" },
        { role: "copy" },
        { role: "paste" },
        { role: "pasteAndMatchStyle" },
        { role: "delete" },
        { role: "selectAll" },
        { type: "separator" },
        // The window hears ⌘K itself (Shell.tsx); the menu shows the key without taking it.
        {
          label: "Search…",
          accelerator: "CmdOrCtrl+K",
          registerAccelerator: false,
          click: () => ports.command("search"),
        },
        { type: "separator" },
        { label: "Speech", submenu: [{ role: "startSpeaking" }, { role: "stopSpeaking" }] },
      ],
    },
    {
      label: "View",
      submenu: [
        // The rail's pages with their keys, fixed by the areas table's order (S3): a key whose
        // area is not drawn has no item, so it does nothing, and no key ever moves.
        ...state.go.map(({ page, label, key }): MenuItemConstructorOptions => ({
          id: goItemId(page),
          label,
          accelerator: `CmdOrCtrl+${key}`,
          click: () => ports.open(page),
        })),
        // R45: Documents, one of the three places Atlas's work lands, after the rail's pages.
        { id: "view-documents", label: "Documents", click: () => ports.open("documents") },
        // The window hears ⌥⌘I itself (Shell.tsx), the inspector key, as with ⌘K.
        {
          label: "What Atlas did",
          accelerator: "Alt+CmdOrCtrl+I",
          registerAccelerator: false,
          click: () => ports.open("trail"),
        },
        { type: "separator" },
        {
          id: "nav-back",
          label: "Back",
          accelerator: "CmdOrCtrl+[",
          enabled: state.back,
          click: () => ports.command("back"),
        },
        {
          id: "nav-forward",
          label: "Forward",
          accelerator: "CmdOrCtrl+]",
          enabled: state.forward,
          click: () => ports.command("forward"),
        },
        { type: "separator" },
        // The rail's fold lives in the window, so the item says both ways.
        { label: "Toggle Sidebar", accelerator: "Ctrl+Cmd+S", click: () => ports.command("fold") },
        { role: "togglefullscreen" },
        ...(state.developer
          ? ([
              { type: "separator" },
              { role: "reload" },
              // Its own ⌥⌘I is What Atlas did's: the developer tools take Chrome's ⌥⌘J.
              { role: "toggleDevTools", accelerator: "Alt+CmdOrCtrl+J" },
            ] satisfies MenuItemConstructorOptions[])
          : []),
      ],
    },
    {
      label: "Voice",
      submenu: [
        ...state.voice,
        { type: "separator" },
        { label: "Connectors…", click: () => ports.open("connectors") },
      ],
    },
    { role: "windowMenu" },
    // macOS adds its own Help search above these.
    {
      role: "help",
      submenu: [
        // The desktop's log, to the user's own server for Esoteria (main/desktop-logs.ts).
        { id: "help-send-logs", label: "Send logs to Esoteria", click: () => ports.sendLogs() },
      ],
    },
  ];
}

/** Typing's own Undo while the app names nothing to undo, so ⌘Z still undoes a field's typing. */
function undoItem(
  verb: "Undo" | "Redo",
  name: string | null,
  accelerator: string,
  ports: AppMenuPorts,
): MenuItemConstructorOptions {
  if (!name) return { role: verb === "Undo" ? "undo" : "redo" };
  const label = name.startsWith(`${verb} `) ? name : `${verb} ${name}`;
  return {
    label,
    accelerator,
    click: () => ports.command(verb === "Undo" ? "undo" : "redo"),
  };
}

export interface MenuBarPorts extends AppMenuPorts {
  developer(): boolean;
  /** The tray's voice and meeting items as they stand now. */
  voice(): MenuItemConstructorOptions[];
  /** Calls `listener` whenever the voice items may have changed; returns the unsubscribe. */
  onChange(listener: () => void): () => void;
  /** Whether an IPC message came from the main window. */
  fromMainWindow(sender: WebContents): boolean;
  /** What needs the user, above the voice items in the Dock's menu (main/needs.ts, ESO-101): it
   * shows even when the menu bar hides Atlas's icon (HIG: don't rely on menu bar extras alone). */
  needs?(): MenuItemConstructorOptions[];
}

/** The channels main answers only on a Mac, which alone has the menu bar and the Dock's badge:
 * elsewhere the window's sends on them go unheard (main/answer.ts, answeredAll). */
export const ONLY_ON_A_MAC: readonly Channel[] = [
  menuEdge.part.setUndo,
  menuEdge.part.setNav,
  menuEdge.part.setGo,
  dockEdge.part.setBadge,
];

/** Installs the menu bar and the Dock's menu on a Mac, rebuilt when the window names a new Undo,
 * the tray's state changes or a window comes forward; serves the Dock's badge. On Linux, takes
 * away the File, Edit, View and Window menus Electron gives every window: a text field's keys
 * (copy, paste, undo) work without them. Windows keeps them. */
export function startMenuBar(ports: MenuBarPorts, platform: string = process.platform): void {
  if (platform === "linux") Menu.setApplicationMenu(null);
  if (platform !== "darwin") return;
  let undo: string | null = null;
  let redo: string | null = null;
  // Back and Forward dim until the window says it has somewhere to go (R68).
  let back = false;
  let forward = false;
  // R199: the pages that do not depend on the areas from launch; the window's list replaces it.
  let go: GoItem[] = [...FIXED_GO];
  const build = () => {
    const voice = ports.voice();
    Menu.setApplicationMenu(
      quietWhileOpen(
        Menu.buildFromTemplate(
          appMenuTemplate(
            { undo, redo, developer: ports.developer(), back, forward, voice, go },
            ports,
          ),
        ),
      ),
    );
    app.dock?.setMenu(
      quietWhileOpen(Menu.buildFromTemplate([...(ports.needs?.() ?? []), ...voice])),
    );
  };
  build();
  const stop = ports.onChange(build);
  app.on("browser-window-focus", build);
  app.on("will-quit", stop);
  answer(menuEdge, {
    setUndo: (event, undoLabel: unknown, redoLabel: unknown) => {
      if (!ports.fromMainWindow(event.sender)) return;
      undo = actionName(undoLabel);
      redo = actionName(redoLabel);
      build();
    },
    setNav: (event, canBack: unknown, canForward: unknown) => {
      if (!ports.fromMainWindow(event.sender)) return;
      back = canBack === true;
      forward = canForward === true;
      build();
    },
    setGo: (event, items: unknown) => {
      if (!ports.fromMainWindow(event.sender)) return;
      go = goItems(items);
      build();
    },
  });
  answer(dockEdge, {
    setBadge: (event, count: unknown) => {
      if (!ports.fromMainWindow(event.sender)) return;
      app.dock?.setBadge(dockBadge(count));
    },
  });
}

/** A name short enough for a menu item, or null. */
function actionName(label: unknown): string | null {
  if (typeof label !== "string") return null;
  const name = label.trim();
  return name && name.length <= 80 ? name : null;
}

/** The badge's text for `count` waiting: none at zero (or anything that isn't a count). */
export function dockBadge(count: unknown): string {
  return typeof count === "number" && Number.isInteger(count) && count > 0 ? String(count) : "";
}
