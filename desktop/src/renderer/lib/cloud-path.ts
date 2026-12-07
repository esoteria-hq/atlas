// A cloud computer path in the one spelling a published file records, as the engine's normal_path
// spells it.
import { HOME_FOLDER } from "../../contract/generated";

const ON_THE_MACHINE = new RegExp(HOME_FOLDER.onTheMachine, "g");
const OWN_FOLDERS = new Set<string>(HOME_FOLDER.ownFolders);
const OLD_TASK_FOLDER = new RegExp(HOME_FOLDER.oldTaskFolder);
const FULL_PATH = new RegExp(HOME_FOLDER.fullPath);

/** `path` with no `./`, no doubled or trailing slashes, the home folder's machine path as `~`, and
 * an old task folder's full path from that folder on. */
export function normalPath(path: string): string {
  let spelled = path
    .trim()
    .replace(/\/{2,}/g, "/")
    .replace(ON_THE_MACHINE, "~");
  while (spelled.startsWith("./")) spelled = spelled.slice(2);
  spelled = spelled.replace(/\/+$/, "");
  return FULL_PATH.exec(spelled.replace(OLD_TASK_FOLDER, "/"))?.[1] ?? spelled;
}

/**
 * Whether a `~/` path is in one of the home folder's own folders or in `movedFolders`, matched
 * exactly.
 */
export function inHomeFolder(path: string, movedFolders: ReadonlySet<string> = new Set()): boolean {
  if (!path.startsWith("~/")) return false;
  const first = path.slice(2).split("/", 1)[0] ?? "";
  return OWN_FOLDERS.has(first) || movedFolders.has(first);
}
