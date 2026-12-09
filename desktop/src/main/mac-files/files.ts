// Files (mac_files) on this Mac, answered when the engine asks: the user's files in the folders
// they
// left on, newest first; nothing macOS keeps only in iCloud is opened, as reading it downloads it.
import { createHash } from "node:crypto";
import { createReadStream, type Stats } from "node:fs";
import { type FileHandle, open, realpath, stat } from "node:fs/promises";
import { basename, dirname, join, relative, resolve, sep } from "node:path";
import type {
  FilesScopeParams,
  FilesScopeResult,
  FilesChangedParams,
  FilesChangedResult,
  FilesFetchParams,
  FilesFetchResult,
  FilesPresentResult,
  MacFile,
  MacFileListed,
  MacFilePresence,
} from "../../contract/generated";
import type { MacFolder } from "../../preload/bridge";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { isReadable, Reach } from "./filter";
import { folderNames } from "../../shared/mac-folders";
import { errorCode } from "../../shared/narrow";
import { FOLDER_PATHS, folderState } from "./folders";
import { onDisk } from "./names";

/** Spotlight's index of the user's files. Its answers may be a little out of step with the files
 * (it indexes a moment after a change), so each file is looked at again before it is listed. */
export interface Spotlight {
  /** Files under `folders` of at most `mostBytes` whose contents changed, or which arrived in their
   * folder (copied, moved, downloaded, unzipped), at `since` or later, and whose contents changed
   * before `before` (Unix seconds; null: no bound on that side). */
  changed(
    folders: readonly string[],
    since: number | null,
    before: number | null,
    mostBytes: number,
  ): Promise<string[]>;
  sized(folders: readonly string[], size: number): Promise<string[]>;
  pages(paths: readonly string[]): Promise<Map<string, number>>;
}

export interface MacFilesPorts {
  /** The user's home folder: paths go over the line from it, as `~/…`. */
  home: string;
  /** Selected on-demand vaults stay outside the background reader, including while disconnected. */
  excludedRoots?(): readonly string[];
  foldersOn(): readonly MacFolder[];
  /** Whether `folder` may be opened now: on a Mac only once the user was asked for it or with
   * Full Disk Access, so opening one never brings up macOS's prompt (`foldersOpen`). */
  foldersOpen(folder: MacFolder): boolean;
  spotlight: Spotlight;
  /** Of `paths`, those macOS keeps only in iCloud, not downloaded: reading one would download it. */
  notDownloaded(paths: readonly string[]): Promise<Set<string>>;
}

const PAGE_FILES = 50;
const CHUNK_BYTES = 1024 * 1024;
const AT_ONCE = 16;
/** A file moved is looked for among at most this many of the same size. */
const MOST_ALIKE = 20;
/** A name placed inside a folder to ask whether files there would be in reach. */
const FOLDER_PROBE = "atlas-scope.txt";
const REMEMBERED = 1_000;

type FilesHandlers = Pick<
  DeviceHandlers,
  "files.scope" | "files.changed" | "files.present" | "files.fetch"
>;

interface Found {
  real: string;
  path: string;
  size: number;
  /** Unix seconds. */
  changed: number;
  stats: Stats;
}

export function macFiles(ports: MacFilesPorts): FilesHandlers {
  const fingerprints = new Fingerprints();
  return {
    "files.scope": (params) => scope(ports, params),
    "files.changed": (params) => changed(ports, fingerprints, params),
    "files.present": ({ files }) => present(ports, fingerprints, files),
    "files.fetch": (params) => fetch(ports, fingerprints, params),
  };
}

async function scope(ports: MacFilesPorts, params: FilesScopeParams): Promise<FilesScopeResult> {
  const reach = await reachNow(ports, params.path);
  if (!params.path.startsWith("~/")) {
    throw new DeviceRefused("bad_request", "Choose the file path as returned by this Mac.");
  }
  let eligible = false;
  let present = false;
  let path = params.path;
  let readPath = params.path;
  try {
    const named = join(ports.home, params.path.slice(2).replace(/\/$/, ""));
    const real = await onDisk(named, () => false);
    const info = await stat(real);
    present = true;
    const place = await reach.place(params.folder ? join(real, FOLDER_PROBE) : real);
    eligible =
      place.kind === "in_reach" &&
      (params.folder ? info.isDirectory() : info.isFile() && isReadable(basename(real)));
    if (place.kind === "in_reach") {
      path = params.folder ? place.path.slice(0, -FOLDER_PROBE.length) : place.path;
      readPath = shownAsRead(ports.home, real) + (params.folder ? "/" : "");
    }
    if (eligible && !params.folder) {
      eligible = !(await ports.notDownloaded([real])).has(real);
    }
    if (eligible) {
      const current = await reachNow(ports, params.path);
      eligible =
        (await current.place(params.folder ? join(real, FOLDER_PROBE) : real)).kind === "in_reach";
    }
  } catch (error) {
    const missing =
      error instanceof Error &&
      "code" in error &&
      (error.code === "ENOENT" || error.code === "ENOTDIR");
    if (!missing) {
      throw new DeviceRefused(
        "no_permission",
        "Atlas could not verify this background file scope. Check permission on this Mac.",
      );
    }
  }
  return {
    path,
    read_path: readPath,
    eligible,
    present,
    reason: eligible
      ? null
      : "This path is outside the enabled background file scope. Enable its folder, select a supported file, or use an on-demand read.",
  };
}

async function changed(
  ports: MacFilesPorts,
  fingerprints: Fingerprints,
  { since, before, cursor, most_bytes, most_pages }: FilesChangedParams,
): Promise<FilesChangedResult> {
  const after = cursor === null ? null : readCursor(cursor);
  const { reach, incomplete } = await readableScope(ports);
  // Past a cursor, only files changed no later than its file are left; a second's slack, since
  // Spotlight's dates are in whole seconds.
  const upTo = after === null ? before : Math.min(before ?? Infinity, after.changed + 1);
  const unreadable = (path: string) =>
    incomplete.push(`${shownAsRead(ports.home, dirname(path))}/`);
  const paths = await indexed(
    reach,
    (folder) => ports.spotlight.changed([folder], since, upTo, most_bytes),
    unreadable,
  );
  const found = (await look(reach, paths, most_bytes, unreadable)).filter(
    (file) =>
      (since === null || file.changed >= since || arrived(file) >= since) &&
      (before === null || file.changed < before) &&
      (after === null || comesAfter(file, after)),
  );
  found.sort(newestFirst);
  const page = found.slice(0, PAGE_FILES);
  const last = page.at(-1);
  const files = await listed(ports, fingerprints, page, most_pages, unreadable);
  const current = await readableScope(ports);
  const permitted = new Set(
    (
      await look(
        current.reach,
        page.map((file) => file.real),
        Infinity,
        unreadable,
      )
    ).map((file) => file.path),
  );
  const missing = [...new Set([...incomplete, ...current.incomplete])];
  return {
    files: files.filter((file) => permitted.has(file.path)),
    cursor: last && found.length > page.length ? writeCursor(last) : null,
    ...(missing.length ? { incomplete_folders: missing } : {}),
  };
}

async function present(
  ports: MacFilesPorts,
  fingerprints: Fingerprints,
  files: MacFileListed[],
): Promise<FilesPresentResult> {
  const { reach, incomplete } = await readableScope(
    ports,
    files.map((file) => file.path),
  );
  const answers: MacFilePresence[] = [];
  const unknown: string[] = [];
  for (const file of files) {
    if (incomplete.some((folder) => file.path.startsWith(folder))) {
      unknown.push(file.path);
      continue;
    }
    const unreadable = (path: string) =>
      incomplete.push(`${shownAsRead(ports.home, dirname(path))}/`);
    if (await isHere(ports.home, reach, file.path, unreadable)) {
      answers.push({ path: file.path, place: "here", moved_to: null });
      continue;
    }
    if (incomplete.some((folder) => file.path.startsWith(folder))) {
      unknown.push(file.path);
      continue;
    }
    const movedTo = await foundAgain(ports, reach, fingerprints, file, unreadable);
    if (movedTo === null && incomplete.length > 0) {
      unknown.push(file.path);
    } else {
      answers.push({ path: file.path, place: movedTo ? "moved" : "gone", moved_to: movedTo });
    }
  }
  return {
    files: answers,
    ...(incomplete.length ? { incomplete_folders: [...new Set(incomplete)] } : {}),
    ...(unknown.length ? { unknown_paths: unknown } : {}),
  };
}

async function isHere(
  home: string,
  reach: Reach,
  path: string,
  unreadable: (path: string) => void,
): Promise<boolean> {
  try {
    return (await look(reach, [await realOf(home, path)], Infinity, unreadable)).length > 0;
  } catch (error) {
    if (!(error instanceof DeviceRefused && error.code === "not_found")) {
      unreadable(join(home, path.slice(2)));
    }
    return false;
  }
}

async function foundAgain(
  ports: MacFilesPorts,
  reach: Reach,
  fingerprints: Fingerprints,
  file: MacFileListed,
  unreadable: (path: string) => void,
): Promise<string | null> {
  const sized = await indexed(
    reach,
    (folder) => ports.spotlight.sized([folder], file.size),
    unreadable,
  );
  const alike = (await look(reach, sized, Infinity, unreadable)).filter(
    (other) => other.size === file.size,
  );
  const inICloud = await ports.notDownloaded(alike.map((other) => other.real));
  const name = basename(file.path);
  const candidates = alike
    .filter((other) => !inICloud.has(other.real))
    .sort((a, b) => Number(basename(b.path) === name) - Number(basename(a.path) === name))
    .slice(0, MOST_ALIKE);
  for (const other of candidates) {
    try {
      if ((await fingerprints.of(other.real, other.stats)) === file.fingerprint) return other.path;
    } catch (error) {
      if (!missingFile(error)) unreadable(other.real);
    }
  }
  return null;
}

async function indexed(
  reach: Reach,
  find: (folder: string) => Promise<string[]>,
  unreadable: (path: string) => void,
): Promise<string[]> {
  const results = await Promise.all(
    reach.foldersOn().map(async (folder) => {
      try {
        return await find(folder);
      } catch {
        unreadable(join(folder, FOLDER_PROBE));
        return [];
      }
    }),
  );
  return results.flat();
}

async function fetch(
  ports: MacFilesPorts,
  fingerprints: Fingerprints,
  { path, fingerprint, offset }: FilesFetchParams,
): Promise<FilesFetchResult> {
  const reach = await reachNow(ports, path);
  const real = await realOf(ports.home, path);
  const [found] = await look(reach, [real]);
  if (!found) {
    const place = await reach.place(real);
    if (place.kind === "switched_off") {
      throw new DeviceRefused(
        "switched_off",
        `${folderNames([place.folder])} is switched off for Atlas on this Mac.`,
      );
    }
    throw new DeviceRefused("bad_request", "That isn't a file Atlas reads on this Mac.");
  }
  const { stats } = found;
  if ((await ports.notDownloaded([real])).has(real)) {
    throw new DeviceRefused(
      "not_downloaded",
      "That file is in iCloud Drive and not downloaded to this Mac, so Atlas left it there.",
    );
  }
  if ((await fingerprints.of(real, stats)) !== fingerprint) {
    throw new DeviceRefused("changed", "That file changed since Atlas listed it.");
  }
  if (!Number.isInteger(offset) || offset < 0 || offset > stats.size) {
    throw new DeviceRefused("bad_request", "That isn't a place in the file.");
  }
  const chunk = Buffer.alloc(Math.min(CHUNK_BYTES, stats.size - offset));
  const file = await open(real, "r");
  try {
    const current = await reachNow(ports, path);
    const place = await current.place(real);
    if (place.kind !== "in_reach") {
      throw new DeviceRefused(
        place.kind === "switched_off" ? "switched_off" : "bad_request",
        "That file is no longer in Atlas's enabled background file scope.",
      );
    }
    const { bytesRead } = await file.read(chunk, 0, chunk.length, offset);
    return {
      data: chunk.subarray(0, bytesRead).toString("base64"),
      size: stats.size,
      end: offset + bytesRead >= stats.size,
    };
  } finally {
    await file.close();
  }
}

function shownAsRead(home: string, real: string): string {
  const under = relative(home, real);
  return under.startsWith("..") || under.startsWith(sep) ? real : `~/${under}`;
}

async function realOf(home: string, path: string): Promise<string> {
  if (!path.startsWith("~/")) {
    throw new DeviceRefused("bad_request", "That isn't a file Atlas reads on this Mac.");
  }
  try {
    return await realpath(join(home, path.slice(2)));
  } catch (error) {
    const code = errorCode(error);
    if (code !== "ENOENT" && code !== "ENOTDIR") {
      throw new DeviceRefused("no_permission", "Atlas could not read this file on this Mac.");
    }
    throw new DeviceRefused("not_found", "That file isn't on this Mac any more.");
  }
}

async function readableScope(
  ports: MacFilesPorts,
  knownPaths: readonly string[] = [],
): Promise<{ reach: Reach; incomplete: string[] }> {
  const allowed: MacFolder[] = [];
  const incomplete: string[] = [];
  for (const folder of ports.foldersOn()) {
    const state = await folderState({ home: ports.home, folder, mayOpen: ports.foldersOpen });
    const prefix = `~/${FOLDER_PATHS[folder]}/`;
    const previouslyKnown = knownPaths.some(
      (path) => path === prefix.slice(0, -1) || path.startsWith(prefix),
    );
    if (
      state === "needs_permission" ||
      state === "unavailable" ||
      (state === "missing" && previouslyKnown)
    ) {
      incomplete.push(prefix);
    } else {
      allowed.push(folder);
    }
  }
  return { reach: await Reach.of(ports.home, allowed, ports.excludedRoots?.() ?? []), incomplete };
}

async function reachNow(ports: MacFilesPorts, path: string): Promise<Reach> {
  const { reach, incomplete } = await readableScope(ports, [path]);
  const requested = path.startsWith("~/") ? resolve(ports.home, path.slice(2)) : path;
  if (
    incomplete.some((folder) => {
      const root = join(ports.home, folder.slice(2, -1));
      return requested === root || requested.startsWith(`${root}/`);
    })
  ) {
    throw new DeviceRefused(
      "no_permission",
      "Atlas cannot read this folder on this Mac. Allow Atlas into it in System Settings, Privacy & Security, Files and Folders.",
    );
  }
  return reach;
}

async function listed(
  ports: MacFilesPorts,
  fingerprints: Fingerprints,
  page: Found[],
  mostPages: number,
  unreadable: (path: string) => void,
): Promise<MacFile[]> {
  const inICloud = await ports.notDownloaded(page.map((file) => file.real));
  const downloaded = page.filter((file) => !inICloud.has(file.real));
  const pages = await ports.spotlight.pages(downloaded.map((file) => file.real));
  const kept = downloaded.filter((file) => (pages.get(file.real) ?? 0) <= mostPages);
  const files = await eachAtOnce(kept, async (file): Promise<MacFile | null> => {
    try {
      const fingerprint = await fingerprints.of(file.real, file.stats);
      const counted = pages.get(file.real) ?? null;
      return {
        path: file.path,
        size: file.size,
        changed: file.changed,
        pages: counted,
        fingerprint,
      };
    } catch (error) {
      if (!missingFile(error)) unreadable(file.real);
      return null;
    }
  });
  return files.filter((file) => file !== null);
}

async function look(
  reach: Reach,
  paths: readonly string[],
  mostBytes = Infinity,
  unreadable?: (path: string) => void,
): Promise<Found[]> {
  const seen = new Set<string>();
  const found = await eachAtOnce([...new Set(paths)], async (at): Promise<Found | null> => {
    try {
      const [real, stats] = await Promise.all([realpath(at), stat(at)]);
      if (!stats.isFile() || !isReadable(basename(real)) || stats.size > mostBytes) return null;
      const place = await reach.place(real);
      if (place.kind !== "in_reach") return null;
      return { real, path: place.path, size: stats.size, changed: stats.mtimeMs / 1000, stats };
    } catch (error) {
      if (!missingFile(error)) unreadable?.(at);
      return null;
    }
  });
  return found.filter((file): file is Found => {
    if (file === null || seen.has(file.real)) return false;
    seen.add(file.real);
    return true;
  });
}

function missingFile(error: unknown): boolean {
  const code = errorCode(error);
  return code === "ENOENT" || code === "ENOTDIR";
}

// Its status-change time, which copying, moving (rename sets it on APFS) and unzipping set.
function arrived(file: Found): number {
  return file.stats.ctimeMs / 1000;
}

function newestFirst(a: Found, b: Found): number {
  return b.changed - a.changed || (a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
}

interface Cursor {
  changed: number;
  path: string;
}

function comesAfter(file: Found, after: Cursor): boolean {
  return file.changed < after.changed || (file.changed === after.changed && file.path > after.path);
}

function writeCursor(file: Found): string {
  return Buffer.from(JSON.stringify([file.changed, file.path])).toString("base64url");
}

function readCursor(cursor: string): Cursor {
  try {
    const place: unknown = JSON.parse(Buffer.from(cursor, "base64url").toString());
    const parts: unknown[] = Array.isArray(place) ? place : [];
    const [changed, path] = parts;
    if (typeof changed === "number" && typeof path === "string") return { changed, path };
  } catch {
    // Refused below.
  }
  throw new DeviceRefused("bad_request", "That cursor isn't one this Mac gave.");
}

/** Each file's SHA-256, worked out again only when the file changed since (by its inode, size and
 * times), so a file sent a chunk at a time is read through once. */
export class Fingerprints {
  private readonly known = new Map<string, { signature: string; fingerprint: string }>();

  /** `opened`, when given, is hashed rather than what is at `real` now, up to `stats.size`. */
  async of(real: string, stats: Stats, opened?: FileHandle): Promise<string> {
    const signature = `${stats.ino}:${stats.size}:${stats.mtimeMs}:${stats.ctimeMs}`;
    const known = this.known.get(real);
    if (known?.signature === signature) return known.fingerprint;
    const hash = createHash("sha256");
    if (opened) {
      const piece = Buffer.alloc(Math.min(stats.size, 1024 * 1024));
      for (let at = 0, got = -1; at < stats.size && got !== 0; at += got) {
        got = (await opened.read(piece, 0, Math.min(piece.length, stats.size - at), at)).bytesRead;
        hash.update(piece.subarray(0, got));
      }
    } else {
      // Without an encoding a file stream yields only Buffers.
      for await (const chunk of createReadStream(real))
        if (Buffer.isBuffer(chunk)) hash.update(chunk);
    }
    const fingerprint = hash.digest("hex");
    this.known.delete(real);
    this.known.set(real, { signature, fingerprint });
    const oldest = this.known.keys().next().value;
    if (this.known.size > REMEMBERED && oldest !== undefined) this.known.delete(oldest);
    return fingerprint;
  }
}

async function eachAtOnce<T, R>(items: readonly T[], work: (item: T) => Promise<R>): Promise<R[]> {
  const answers = Array.from<R>({ length: items.length });
  const queue = items.entries();
  const worker = async () => {
    for (const [index, item] of queue) answers[index] = await work(item);
  };
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, items.length) }, worker));
  return answers;
}
