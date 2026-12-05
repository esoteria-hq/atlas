// A cloud computer path in the one spelling a published file records, as the engine's normal_path
// spells it.

const ON_THE_MACHINE = /(?<![\w./-])\/data\/home(?=\/|(?![\w.-]))/g;
const OWN_FOLDERS = new Set([
  "chats",
  "routines",
  "uploads",
  "downloads",
  "earlier",
  "coding-jobs",
]);

const FULL_PATH = /^\/(?:data\/tasks\/[0-9a-f]{64}\/)?((?:work|downloads|projects)\/.+)$/;

/** `path` with no `./`, no doubled or trailing slashes, the home folder's machine path as `~`, and
 * an old task folder's full path from that folder on. */
export function normalPath(path: string): string {
  let spelled = path
    .trim()
    .replace(/\/{2,}/g, "/")
    .replace(ON_THE_MACHINE, "~");
  while (spelled.startsWith("./")) spelled = spelled.slice(2);
  spelled = spelled.replace(/\/+$/, "");
  return FULL_PATH.exec(spelled)?.[1] ?? spelled;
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
