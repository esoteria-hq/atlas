// Files' folders by the names the rep knows them, and several of them in a sentence: what main says
// in a refusal and what On this Mac shows come from here.
import type { MacFolder } from "../preload/bridge";

export const FOLDER_NAMES: Record<MacFolder, string> = {
  desktop: "Desktop",
  documents: "Documents",
  downloads: "Downloads",
  icloud_drive: "iCloud Drive",
};

/** The folders as the rep reads them in a sentence: "Desktop and Downloads". */
export function folderNames(folders: readonly MacFolder[]): string {
  const names = folders.map((folder) => FOLDER_NAMES[folder]);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names.join("");
}
