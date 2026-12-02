// Whether macOS gives Atlas Full Disk Access, found by opening macOS's own privacy database, which
// opens only with it and is on every Mac, and whether Files may open one of the user's folders:
// with Full Disk Access, or once the user's own press asked macOS for that folder
// (docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md). Never prompts.
import { closeSync, openSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import type { GrantState, MacFolder } from "../preload/bridge";
import { errorCode } from "../shared/narrow";
import { readFoldersAsked, writeFoldersAsked } from "./desktop-state";

export function fullDiskAccess(): GrantState {
  try {
    closeSync(openSync(join(homedir(), "Library/Application Support/com.apple.TCC/TCC.db"), "r"));
    return "granted";
  } catch (error) {
    const code = errorCode(error);
    return code === "EPERM" || code === "EACCES" ? "prompt" : "unknown";
  }
}

let asked: Set<MacFolder> | null = null;
const askedFolders = (): Set<MacFolder> => (asked ??= new Set(readFoldersAsked()));

/** Whether Files may open `folder` now without bringing up a macOS prompt nobody pressed for:
 * macOS shows a folder's prompt only the first time it is opened, so one the user was asked for
 * opens, or is refused, quietly ever after. Off a Mac there is nothing to ask. */
export function foldersOpen(folder: MacFolder): boolean {
  if (process.platform !== "darwin") return true;
  return askedFolders().has(folder) || fullDiskAccess() === "granted";
}

/** The user pressed to let Atlas into `folders`: opening each now shows macOS's prompt. */
export function folderAsked(folders: readonly MacFolder[]): void {
  const now = askedFolders();
  if (folders.every((folder) => now.has(folder))) return;
  for (const folder of folders) now.add(folder);
  try {
    writeFoldersAsked([...now]);
  } catch {
    // Kept for this launch; the next one asks again, which macOS answers without a prompt.
  }
}
