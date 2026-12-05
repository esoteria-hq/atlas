// Files' folders by the names the user knows them: what main says in a refusal and On this Mac
// shows.
import type { MacFolder } from "../preload/bridge";

export const FOLDER_NAMES: Record<MacFolder, string> = {
  desktop: "Desktop",
  documents: "Documents",
  downloads: "Downloads",
  icloud_drive: "iCloud Drive",
};

export function folderNames(folders: readonly MacFolder[]): string {
  const names = folders.map((folder) => FOLDER_NAMES[folder]);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names.join("");
}
