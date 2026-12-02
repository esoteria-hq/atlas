// The folders Files reads on this Mac (Desktop, Documents, Downloads, iCloud Drive): where each is,
// and whether macOS lets Atlas into it, found by opening it. On a Mac a folder is opened only once
// the user's own press asked macOS for it, or with Full Disk Access (`foldersOpen`): the first
// opening brings up macOS's prompt, which must never come at a moment nobody pressed for. Their
// names as the user knows them are src/shared/mac-folders.ts.
import { opendirSync } from "node:fs";
import { opendir } from "node:fs/promises";
import { join } from "node:path";
import type { MacFolder } from "../../preload/bridge";
import { errorCode } from "../../shared/narrow";

/** Each folder, from the user's home folder. */
export const FOLDER_PATHS: Record<MacFolder, string> = {
  desktop: "Desktop",
  documents: "Documents",
  downloads: "Downloads",
  icloud_drive: "Library/Mobile Documents/com~apple~CloudDocs",
};

/** Where a folder is looked for, and whether Atlas may open it now without a macOS prompt
 * (`foldersOpen` in full-disk-access.ts). */
export interface FolderLook {
  home: string;
  folder: MacFolder;
  mayOpen(folder: MacFolder): boolean;
}

/** Whether macOS lets Atlas into the folder; one that isn't on this Mac (iCloud Drive never set
 * up) holds nothing to refuse. */
export async function folderAccess(look: FolderLook): Promise<"allowed" | "needs_permission"> {
  return (await folderState(look)) === "needs_permission" ? "needs_permission" : "allowed";
}

/** Whether Atlas can open the folder now, as `folderState` finds it but at once, for the device
 * line's frames: one Atlas may not open yet, one macOS keeps it out of and one that isn't on
 * this Mac are all closed. */
export function folderOpensNow({ home, folder, mayOpen }: FolderLook): boolean {
  if (!mayOpen(folder)) return false;
  try {
    opendirSync(join(home, FOLDER_PATHS[folder])).closeSync();
    return true;
  } catch {
    return false;
  }
}

/** Background inventory distinguishes unreadable scope from an optional folder that is absent. A
 * folder Atlas may not open yet waits on the user's press, never opened. */
export async function folderState({
  home,
  folder,
  mayOpen,
}: FolderLook): Promise<"allowed" | "missing" | "needs_permission" | "unavailable"> {
  if (!mayOpen(folder)) return "needs_permission";
  try {
    const opened = await opendir(join(home, FOLDER_PATHS[folder]));
    await opened.close();
    return "allowed";
  } catch (error) {
    const code = errorCode(error);
    if (code === "ENOENT") return "missing";
    return code === "EPERM" || code === "EACCES" ? "needs_permission" : "unavailable";
  }
}
