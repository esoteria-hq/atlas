// Electron floating BrowserWindow and native `.app` drag handler for the macOS permission coach.
import { existsSync } from "node:fs";
import { join, resolve } from "node:path";
import { app, BrowserWindow, screen, shell, systemPreferences } from "electron";
import { answer, tell } from "../answer";
import { loadAtlasPage } from "../app-page";
import { mayOpenDevTools } from "../developer";
import { openGrantSettings, readGrants, type GrantPorts } from "../grants";
import { showMainWindow } from "../windows";
import { permissionCoachEdge } from "../../preload/edges/permission-coach";
import type { CoachGrantKey, CoachView } from "../../preload/permission-coach";
import {
  COACH_SIZE,
  computeCoachBounds,
  createPermissionCoach,
  type PermissionCoachController,
} from "./controller";
import { dragPreviewIcon, primeDragFallbackIcon } from "./drag-icon";
import { findSystemSettingsBounds } from "./settings-bounds";

const SETTINGS_URL_TO_COACH: readonly [string, CoachGrantKey][] = [
  ["Privacy_Accessibility", "accessibility"],
  ["Privacy_ListenEvent", "input_monitoring"],
  ["Privacy_ScreenCapture", "screen_recording"],
  ["Privacy_AllFiles", "full_disk_access"],
];

/** Extracts the CoachGrantKey from a macOS System Settings privacy URL, or null when unrelated. */
function coachKeyForSettingsUrl(url: string): CoachGrantKey | null {
  for (const [marker, key] of SETTINGS_URL_TO_COACH) {
    if (url.includes(marker)) return key;
  }
  return null;
}

/** Resolves the `.app` bundle path dragged into macOS System Settings. In packaged builds this is
 * always the running Atlas.app; in unpackaged dev builds it only uses an explicit override or an
 * installed `/Applications/Atlas.app` so dev never drags `Electron.app` into TCC. */
function atlasAppBundlePath(): string | null {
  if (process.platform !== "darwin") return null;
  const override = process.env.ATLAS_COACH_APP_PATH?.trim();
  if (override && override.endsWith(".app") && existsSync(override)) return override;
  if (app.isPackaged) {
    const bundle = resolve(process.execPath, "..", "..", "..");
    if (bundle.endsWith(".app") && existsSync(bundle)) return bundle;
  }
  const installed = "/Applications/Atlas.app";
  if (existsSync(installed)) return installed;
  return null;
}

const SYSTEM_SETTINGS_APP = "/System/Applications/System Settings.app";
const SYSTEM_PREFERENCES_APP = "/System/Applications/System Preferences.app";
const DRAG_YIELD_TIMEOUT_MS = 15_000;

function systemSettingsAppPath(): string {
  return existsSync(SYSTEM_SETTINGS_APP) ? SYSTEM_SETTINGS_APP : SYSTEM_PREFERENCES_APP;
}

function isSelfWorkspaceActivation(
  userInfo: Record<string, unknown> | undefined,
  pid: number,
): boolean {
  if (!userInfo) return false;
  if (userInfo["NSApplicationProcessIdentifier"] === pid) return true;
  const appValue = userInfo["NSWorkspaceApplicationKey"];
  return typeof appValue === "string" && appValue.includes(` - ${pid})`);
}

let activeCoach: PermissionCoachController | null = null;

/** Opens the floating drag-to-allow coach if `url` targets a supported macOS Privacy & Security
 * list pane and the coach is active; returns true when handled. */
export async function openCoachForSettingsUrl(url: string): Promise<boolean> {
  const key = coachKeyForSettingsUrl(url);
  if (!key || !activeCoach) return false;
  await activeCoach.start([key]);
  return activeCoach.currentView() !== null;
}

export function startPermissionCoach(grants: GrantPorts): PermissionCoachController {
  let win: BrowserWindow | null = null;
  let ready = false;
  let latestView: CoachView | null = null;
  let dragYieldArmed = false;
  let dragYieldTimer: ReturnType<typeof setTimeout> | null = null;

  const disarmDragYield = () => {
    dragYieldArmed = false;
    if (dragYieldTimer) {
      clearTimeout(dragYieldTimer);
      dragYieldTimer = null;
    }
  };

  const armDragYield = () => {
    disarmDragYield();
    dragYieldArmed = true;
    dragYieldTimer = setTimeout(disarmDragYield, DRAG_YIELD_TIMEOUT_MS);
  };

  // macOS promotes the drag-source app to frontmost on mouseUp, leaving System Settings' password
  // sheet visible while keystrokes go to Atlas. Yielding activation back restores typing.
  const workspaceSubId =
    process.platform === "darwin"
      ? systemPreferences.subscribeWorkspaceNotification(
          "NSWorkspaceDidActivateApplicationNotification",
          (_event, userInfo) => {
            if (!dragYieldArmed || !latestView?.visible) return;
            if (!isSelfWorkspaceActivation(userInfo, process.pid)) return;
            disarmDragYield();
            void shell.openPath(systemSettingsAppPath());
          },
        )
      : null;

  const ensureWindow = (): BrowserWindow => {
    if (win && !win.isDestroyed()) return win;
    ready = false;
    const made = new BrowserWindow({
      width: COACH_SIZE.width,
      height: COACH_SIZE.height,
      show: false,
      frame: false,
      transparent: true,
      resizable: false,
      movable: true,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      hasShadow: false,
      focusable: false,
      acceptFirstMouse: true,
      type: process.platform === "darwin" ? "panel" : "toolbar",
      webPreferences: {
        preload: join(__dirname, "../preload/index.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        devTools: mayOpenDevTools(),
        backgroundThrottling: false,
      },
    });
    // Float above System Settings while staying below macOS Touch ID / password auth sheets.
    made.setAlwaysOnTop(true, "floating");
    made.setVisibleOnAllWorkspaces(true, {
      visibleOnFullScreen: true,
      skipTransformProcessType: true,
    });
    made.on("closed", () => {
      if (win === made) {
        win = null;
        ready = false;
      }
    });
    void loadAtlasPage(made, "permission-coach");
    win = made;
    return made;
  };

  const pushView = (view: CoachView) => {
    latestView = view;
    void primeDragFallbackIcon(atlasAppBundlePath());
    const current = ensureWindow();
    if (ready && !current.isDestroyed()) {
      tell(current.webContents, permissionCoachEdge.part.onView, view);
    }
    if (!current.isVisible()) {
      if (ready) current.showInactive();
      else {
        current.once("ready-to-show", () => {
          if (latestView?.visible && !current.isDestroyed()) current.showInactive();
        });
      }
    }
  };

  const positionWindow = async () => {
    const current = win;
    if (!current || current.isDestroyed() || !latestView?.visible) return;
    const settingsBounds = await findSystemSettingsBounds();
    if (current.isDestroyed() || !latestView?.visible) return;
    const display = settingsBounds
      ? screen.getDisplayMatching(settingsBounds)
      : screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
    const placed = computeCoachBounds(settingsBounds, display.workArea, COACH_SIZE);
    const now = current.getBounds();
    if (now.x !== placed.x || now.y !== placed.y) {
      current.setBounds(placed, false);
    }
  };

  const controller = createPermissionCoach({
    platform: process.platform,
    appName: "Atlas",
    canDrag: () => atlasAppBundlePath() !== null,
    readGrants: (keys) => readGrants(grants, keys),
    openPane: (key) => openGrantSettings(grants, key),
    show: pushView,
    hide: () => {
      disarmDragYield();
      latestView = null;
      if (win && !win.isDestroyed()) win.hide();
    },
    position: positionWindow,
    focusMainWindow: () => {
      disarmDragYield();
      if (process.platform === "darwin") app.focus({ steal: true });
      showMainWindow();
    },
    reopen: () => {
      disarmDragYield();
      app.relaunch();
      app.quit();
    },
    setTimeout: (fn, ms) => {
      const handle = setTimeout(fn, ms);
      return () => clearTimeout(handle);
    },
  });

  answer(permissionCoachEdge, {
    ready: () => {
      ready = true;
      if (latestView && win && !win.isDestroyed()) {
        tell(win.webContents, permissionCoachEdge.part.onView, latestView);
        if (latestView.visible && !win.isVisible()) win.showInactive();
      }
    },
    act: (_event, action) => {
      void controller.act(action);
    },
    startDrag: (event, iconDataUrl?: string) => {
      const bundle = atlasAppBundlePath();
      if (!bundle) return;
      if (process.platform === "darwin" && latestView?.visible) armDragYield();
      event.sender.startDrag({
        file: bundle,
        icon: dragPreviewIcon(iconDataUrl),
      });
    },
  });

  app.once("before-quit", () => {
    disarmDragYield();
    if (workspaceSubId !== null) {
      systemPreferences.unsubscribeWorkspaceNotification(workspaceSubId);
    }
    controller.stop();
    if (activeCoach === controller) activeCoach = null;
    if (win && !win.isDestroyed()) win.destroy();
  });

  activeCoach = controller;
  return controller;
}
