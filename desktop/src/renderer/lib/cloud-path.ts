// A cloud computer path in the one spelling a published file records (`~/…`, or `work/…` for a task
// with no folder in the home folder), as the engine's `normal_path`
// (atlas/store/published_files.py) spells it, and which `~/` paths are the cloud computer's.

// The home folder's machine path, as `home_paths.as_shown` (atlas/home_paths.py) finds it.
const ON_THE_MACHINE = /(?<![\w./-])\/data\/home(?=\/|(?![\w.-]))/g;
// The home folder's own folders (`home_paths.OWN_FOLDERS`), coding jobs' among them: a `~/` path
// into one is on the cloud computer, never the Mac (whose own are `~/Downloads` and a Mac coding
// job's `~/Atlas/coding-jobs`).
const OWN_FOLDERS = new Set([
  "chats",
  "routines",
  "uploads",
  "downloads",
  "earlier",
  "coding-jobs",
]);

// A task's folder written in full: its own (`/data/tasks/<digest>/work/…`) or the sandbox's mount
// (`/work/…`). Any other absolute path stays as it is.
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

/** Whether a `~/` path is in one of the home folder's own folders or in one of `movedFolders`, the
 * folders old Projects moved to at its top as the cloud computer named them, matched exactly, as
 * `home_paths.in_home_folder` decides. The engine sends those folders with a session's files
 * (`artifact.list`'s `home_projects`). */
export function inHomeFolder(path: string, movedFolders: ReadonlySet<string> = new Set()): boolean {
  if (!path.startsWith("~/")) return false;
  const first = path.slice(2).split("/", 1)[0] ?? "";
  return OWN_FOLDERS.has(first) || movedFolders.has(first);
}
