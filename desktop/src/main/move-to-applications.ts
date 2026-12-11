// Prompting packaged macOS launches outside /Applications to move, and probing read-only mounts.
import { accessSync, constants } from "node:fs";
import { dirname } from "node:path";
import { app, dialog, type MessageBoxOptions } from "electron";
import { isRecord } from "../shared/narrow";
import { isVerifyRun } from "./verify-run";

const MOVE_ERROR_TITLE = "Couldn't Move Atlas";
const MOVE_ERROR_DETAIL = "Move Atlas to the Applications folder manually, then reopen Atlas.";

export interface MoveToApplicationsDeps {
  platform: NodeJS.Platform;
  isPackaged: boolean;
  isVerifyRun: boolean;
  atlasHomeOverride: boolean;
  isInApplicationsFolder(): boolean;
  moveToApplicationsFolder(): boolean;
  showMessageBox(options: MessageBoxOptions): Promise<{ response: number }>;
  showErrorBox(title: string, content: string): void;
  /** Checks whether the app bundle sits on a read-only volume (for example a mounted DMG). */
  isOnReadOnlyVolume?: () => boolean;
  /** Bundle path probed by default when `isOnReadOnlyVolume` is omitted. */
  appPath?: string;
}

/** Whether `path` resides on a read-only filesystem (`EROFS`). */
export function isOnReadOnlyVolume(
  path: string | undefined,
  probeWritable: (target: string) => void = (target) => accessSync(target, constants.W_OK),
): boolean {
  if (!path) return false;
  try {
    probeWritable(path);
    return false;
  } catch (error) {
    return isRecord(error) && error["code"] === "EROFS";
  }
}

/** Real Electron and OS dependencies for move-to-Applications checks. */
function electronMoveDeps(): MoveToApplicationsDeps {
  return {
    platform: process.platform,
    isPackaged: app.isPackaged,
    isVerifyRun: isVerifyRun(),
    atlasHomeOverride: Boolean(process.env["ATLAS_HOME"]),
    isInApplicationsFolder: () => app.isInApplicationsFolder(),
    moveToApplicationsFolder: () => app.moveToApplicationsFolder(),
    showMessageBox: (options) => dialog.showMessageBox(options),
    showErrorBox: (title, content) => dialog.showErrorBox(title, content),
    appPath: dirname(app.getPath("exe")),
  };
}

function applies(deps: MoveToApplicationsDeps): boolean {
  return (
    deps.platform === "darwin" && deps.isPackaged && !deps.isVerifyRun && !deps.atlasHomeOverride
  );
}

/** Whether packaged macOS Atlas cannot update in place because it is outside /Applications or on a
 * read-only volume. */
export function needsMoveToApplications(
  deps: MoveToApplicationsDeps = electronMoveDeps(),
): boolean {
  if (!applies(deps)) return false;
  if (!deps.isInApplicationsFolder()) return true;
  return deps.isOnReadOnlyVolume ? deps.isOnReadOnlyVolume() : isOnReadOnlyVolume(deps.appPath);
}

/** Prompts at startup when packaged macOS Atlas is outside /Applications; returns true when
 * Electron started moving and will relaunch. */
export async function promptMoveToApplicationsIfNeeded(
  deps: MoveToApplicationsDeps = electronMoveDeps(),
): Promise<boolean> {
  if (!applies(deps) || deps.isInApplicationsFolder()) return false;
  const { response } = await deps.showMessageBox({
    type: "question",
    message: "Move Atlas to the Applications folder?",
    detail: "Atlas cannot install updates from its current location. It will reopen after moving.",
    buttons: ["Move to Applications", "Not Now"],
    defaultId: 0,
    cancelId: 1,
  });
  if (response !== 0) return false;
  try {
    if (deps.moveToApplicationsFolder()) return true;
  } catch {
    /* Shown in the error dialog below. */
  }
  deps.showErrorBox(MOVE_ERROR_TITLE, MOVE_ERROR_DETAIL);
  return false;
}

/** Moves packaged macOS Atlas to /Applications; null once moving, else a user-facing error. */
export function moveToApplications(
  deps: MoveToApplicationsDeps = electronMoveDeps(),
): string | null {
  if (deps.platform !== "darwin" || !deps.isPackaged) return MOVE_ERROR_DETAIL;
  try {
    if (deps.moveToApplicationsFolder()) return null;
  } catch {
    /* Returned below. */
  }
  return MOVE_ERROR_DETAIL;
}
