// Files anywhere on this Mac for chat (files.search, files.list), answered when the engine asks at
// the rep's request (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md): the
// home folder and every mounted drive, found with Spotlight (a walk over names where it can't help),
// each path followed to where it really is first, and nothing where passwords and sign-ins are kept.
// The LLM wiki's own asks, kept to the Wiki folders and Filter 1, are files.ts.
import type { Dirent, Stats } from "node:fs";
import { open, readFile, readdir, realpath, stat } from "node:fs/promises";
import { basename, dirname, join, relative, resolve, sep } from "node:path";
import type {
  FilesListParams,
  FilesListResult,
  FilesOpenParams,
  FilesOpenResult,
  FilesReadParams,
  FilesReadResult,
  FilesSearchParams,
  FilesSearchResult,
  FoundMacFile,
  MacFolderEntry,
} from "../../contract/generated";
import type { MacFileBytes, MacFileHere, MacFolder } from "../../preload/bridge";
import { folderNames } from "../../shared/mac-folders";
import { errorCode } from "../../shared/narrow";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { Fingerprints } from "./files";
import { FOLDER_PATHS } from "./folders";
import { kindOf } from "./kinds";
import { entryIn, NotOnDisk, onDisk } from "./names";
import { offLimitsOn } from "./off-limits";
import { folded, wordsOf } from "./words";

/** What Spotlight is asked: words in a file's contents or name, words in its name, its kind, and
 * when its contents changed. Kind and the bounds are checked again on each file found, since
 * Spotlight's index may lag a change. */
export type SpotlightQuery = Pick<
  FilesSearchParams,
  "words" | "name" | "kind" | "changed_after" | "changed_before"
>;

/** A path Spotlight found, and when its contents changed as Spotlight last saw (Unix seconds; null
 * when it doesn't say). */
export interface SpotlightHit {
  path: string;
  changed: number | null;
}

export interface AnywhereSpotlight {
  /** Every path under `scopes` matching `query`, in no order; null when Spotlight can't search
   * there. */
  search(query: SpotlightQuery, scopes: readonly string[]): Promise<SpotlightHit[] | null>;
  /** Whether Spotlight indexes the drive mounted at `drive`. */
  indexes(drive: string): Promise<boolean>;
}

export interface AnywherePorts {
  /** The rep's home folder: `~` in every path over the line. */
  home: string;
  /** The macOS account's own home (`os.userInfo().homedir`), never read from HOME: `home` unless
   * Atlas was started with a stand-in HOME, which then keeps every ask inside `home`. */
  accountHome: string;
  /** Where macOS mounts drives: `/Volumes`. */
  volumes: string;
  /** Atlas's own folders on this Mac, off-limits with the rest. */
  atlasFolders(): readonly string[];
  /** Obsidian vaults connected here: read like any folder, changed only through Obsidian. */
  vaults(): readonly string[];
  spotlight: AnywhereSpotlight;
  /** Of `paths`, those macOS keeps only in iCloud. */
  notDownloaded(paths: readonly string[]): Promise<Set<string>>;
  /** Download a file macOS keeps only in iCloud, waiting a while: whether it is here now. */
  download(real: string): Promise<boolean>;
  /** Move a file or folder to the Trash, where the rep can put it back. */
  trash(real: string): Promise<void>;
  /** Open a file or folder on the screen: in its own app, or shown selected in Finder. */
  open(real: string, how: FilesOpenParams["how"]): Promise<void>;
  /** Whether macOS lets Atlas into a folder it guards; asking shows its prompt the first time. */
  access(folder: MacFolder): Promise<"allowed" | "needs_permission">;
}

/** A files.read answer carries at most this many bytes. */
export const CHUNK_BYTES = 1024 * 1024;
/** Spotlight's paths looked at, at most, for one search, and walked paths kept. */
const MOST_LOOKED = 5_000;
/** Spotlight's paths looked at in one go, newest first, until enough are found. */
const LOOKED_AT_A_TIME = 256;
/** Entries a walk over names looks at, at most. */
const MOST_WALKED = 20_000;
/** Files looked at side by side. */
const AT_ONCE = 16;
/** The folders macOS asks the rep before letting Atlas in. */
const GUARDED: readonly MacFolder[] = ["desktop", "documents", "downloads"];

type AnywhereHandlers = Pick<
  DeviceHandlers,
  "files.search" | "files.list" | "files.read" | "files.open"
>;

/** A path the engine named, where it really is and how the rep sees it. */
export interface Resolved {
  real: string;
  shown: string;
}

export function macFilesAnywhere(ports: AnywherePorts): AnywhereHandlers {
  const fingerprints = new Fingerprints();
  return {
    "files.search": (params) => search(ports, params),
    "files.list": (params) => list(ports, params),
    "files.read": (params) => read(ports, fingerprints, params),
    "files.open": (params) => openOnScreen(ports, params),
  };
}

async function openOnScreen(
  ports: AnywherePorts,
  { path, how }: FilesOpenParams,
): Promise<FilesOpenResult> {
  const file = await places(ports).resolve(path);
  if (how === "app" && runs(file.real, await stat(file.real))) {
    throw new DeviceRefused(
      "bad_request",
      `${file.shown} is a program or script, which opening would run: Atlas only shows it in Finder.`,
    );
  }
  await ports.open(file.real, how);
  return { path: file.shown };
}

/** Opening these starts a program: apps, installers, scripts, location files (which open any
 * address they hold, a program's or another app's scheme too) and any file marked runnable. */
const RUNS =
  /\.(app|command|sh|bash|zsh|csh|tool|workflow|action|terminal|pkg|mpkg|jar|run|webloc|inetloc|fileloc|afploc|ftploc)$/i;

function runs(real: string, stats: Stats): boolean {
  return RUNS.test(real) || (stats.isFile() && (stats.mode & 0o111) !== 0);
}

/** The file or folder at `path` when it is on this Mac and Atlas may reach it; null otherwise, so
 * a card from another computer says it isn't here. */
export async function hereOnThisMac(
  ports: AnywherePorts,
  path: string,
): Promise<MacFileHere | null> {
  const place = places(ports);
  try {
    const found = await place.look((await place.resolve(path)).real);
    if (!found) return null;
    const cut = found.shown.lastIndexOf("/");
    return {
      path: found.shown,
      name: basename(found.real),
      folder: cut > 0 ? found.shown.slice(0, cut) : found.shown,
      kind: found.kind,
      size: found.kind === "folder" ? 0 : found.stats.size,
    };
  } catch {
    return null;
  }
}

/** The most a Mac file card previews: past it, the rep opens the file in its own app. */
export const MOST_PREVIEWED = 25 * 1024 * 1024;

/** The file at `path`, whole, for its preview in the side pane, when it is on this Mac, Atlas may
 * reach it, it is here rather than only in iCloud, and it is no more than `MOST_PREVIEWED`; null
 * otherwise, as a card from another computer is. */
export async function readOnThisMac(
  ports: AnywherePorts,
  path: string,
): Promise<MacFileBytes | null> {
  const place = places(ports);
  try {
    const found = await place.look((await place.resolve(path)).real);
    if (!found || found.kind === "folder" || !found.stats.isFile()) return null;
    if (found.stats.size > MOST_PREVIEWED) return null;
    if ((await ports.notDownloaded([found.real])).has(found.real)) return null;
    const data = await readFile(found.real);
    if (data.length > MOST_PREVIEWED) return null;
    return { name: basename(found.real), size: data.length, data: new Uint8Array(data) };
  } catch {
    return null;
  }
}

/** Open `path` on the screen when it is on this Mac and Atlas may reach it: whether it opened. */
export async function openOnThisMac(
  ports: AnywherePorts,
  path: string,
  how: FilesOpenParams["how"],
): Promise<boolean> {
  try {
    await openOnScreen(ports, { path, how });
    return true;
  } catch {
    return false;
  }
}

async function search(ports: AnywherePorts, params: FilesSearchParams): Promise<FilesSearchResult> {
  const place = places(ports);
  const scopes = params.folder
    ? [(await place.resolve(params.folder)).real]
    : [await realpath(ports.home), await realpath(ports.volumes)];
  await place.allowedInto(scopes);
  // Spotlight floods a search with ~/Library's caches and app data the rep never made.
  const intoLibrary = scopes.some((scope) => isWithin(scope, place.library));
  const hits = (await ports.spotlight.search(params, scopes))?.filter(
    (hit) => (intoLibrary || !isWithin(hit.path, place.library)) && !place.offLimits(hit.path),
  );
  const toWalk = hits?.length ? await unindexedDrives(ports, scopes) : scopes;
  const walkedPaths = await walk(place, toWalk, [params.words, params.name]);
  const fromWalk = await eachAtOnce(walkedPaths.slice(0, MOST_LOOKED), (path) => place.look(path));
  const fromSpotlight = await newestOf(place, hits ?? [], params);
  const seen = new Set<string>();
  const found = [...fromSpotlight.found, ...fromWalk].filter((file): file is Looked => {
    if (file === null || seen.has(file.real) || !matches(file, params)) return false;
    seen.add(file.real);
    return true;
  });
  found.sort((a, b) => b.changed - a.changed || (a.shown < b.shown ? -1 : 1));
  const page = found.slice(0, params.limit);
  const inICloud = await ports.notDownloaded(page.map((file) => file.real));
  return {
    files: page.map((file): FoundMacFile => ({
      path: file.shown,
      size: file.kind === "folder" ? 0 : file.stats.size,
      changed: file.changed,
      kind: file.kind,
      only_in_icloud: inICloud.has(file.real),
    })),
    more: found.length > page.length || fromSpotlight.unlooked || walkedPaths.length > MOST_LOOKED,
    walked: toWalk.length > 0,
  };
}

/** Of Spotlight's hits, the files matching `params`, looked at newest first by the date Spotlight
 * holds for each, a batch at a time, until one more than a page has matched or `MOST_LOOKED` were
 * looked at: however many match, in whatever order mdfind gives them, the newest are found. The
 * date is checked again on each file, as the index may lag a change. */
async function newestOf(
  place: Places,
  hits: readonly SpotlightHit[],
  params: FilesSearchParams,
): Promise<{ found: Looked[]; unlooked: boolean }> {
  const newest = [...hits].sort((a, b) => (b.changed ?? -Infinity) - (a.changed ?? -Infinity));
  const found: Looked[] = [];
  let at = 0;
  while (at < newest.length && at < MOST_LOOKED && found.length <= params.limit) {
    const batch = newest.slice(at, Math.min(at + LOOKED_AT_A_TIME, MOST_LOOKED));
    const looked = await eachAtOnce(batch, (hit) => place.look(hit.path));
    found.push(...looked.filter((file): file is Looked => file !== null && matches(file, params)));
    at += batch.length;
  }
  return { found, unlooked: at < newest.length };
}

/** Of the drives under `scopes`, those Spotlight doesn't index: walked by names instead. A scope
 * inside such a drive is walked itself. */
async function unindexedDrives(ports: AnywherePorts, scopes: readonly string[]): Promise<string[]> {
  const volumes = await realpath(ports.volumes);
  const unindexed: string[] = [];
  for (const scope of scopes) {
    let drives: string[] = [];
    if (scope === volumes) {
      const entries = await readdir(volumes, { withFileTypes: true }).catch(() => []);
      // A link here (Macintosh HD, to /) is the startup disk, searched with the home folder.
      drives = entries.filter((entry) => entry.isDirectory()).map((e) => join(volumes, e.name));
    } else if (isWithin(scope, volumes)) {
      drives = [join(volumes, relative(volumes, scope).split(sep)[0] ?? "")];
    }
    for (const drive of drives) {
      if (!(await ports.spotlight.indexes(drive)))
        unindexed.push(scope === volumes ? drive : scope);
    }
  }
  return unindexed;
}

function matches(file: Looked, params: FilesSearchParams): boolean {
  const name = folded(basename(file.real));
  return (
    (params.kind === null || file.kind === params.kind) &&
    (params.name === null || wordsOf(params.name).every((word) => name.includes(word))) &&
    (params.changed_after === null || file.changed >= params.changed_after) &&
    (params.changed_before === null || file.changed < params.changed_before)
  );
}

async function list(
  ports: AnywherePorts,
  { path, hidden, limit }: FilesListParams,
): Promise<FilesListResult> {
  const place = places(ports);
  const folder = await place.resolve(path);
  await place.allowedInto([folder.real]);
  let entries: Dirent[];
  try {
    entries = await readdir(folder.real, { withFileTypes: true });
  } catch (error) {
    throw refusalFor(error, folder.shown);
  }
  const shown = entries.filter(
    (entry) =>
      (hidden || !entry.name.startsWith(".")) && !place.offLimits(join(folder.real, entry.name)),
  );
  const looked = await eachAtOnce(shown, (entry) => place.look(join(folder.real, entry.name)));
  const kept = looked.filter((entry): entry is Looked => entry !== null);
  kept.sort(
    (a, b) =>
      Number(b.kind === "folder") - Number(a.kind === "folder") ||
      basename(a.real).localeCompare(basename(b.real)),
  );
  return {
    path: folder.shown,
    entries: kept.slice(0, limit).map((entry): MacFolderEntry => ({
      name: basename(entry.shown),
      folder: entry.kind === "folder",
      size: entry.kind === "folder" ? 0 : entry.stats.size,
      changed: entry.changed,
    })),
    more: Math.max(0, kept.length - limit),
  };
}

async function read(
  ports: AnywherePorts,
  fingerprints: Fingerprints,
  { path, fingerprint, offset }: FilesReadParams,
): Promise<FilesReadResult> {
  const file = await places(ports).resolve(path);
  if (
    (await ports.notDownloaded([file.real])).has(file.real) &&
    !(await ports.download(file.real))
  ) {
    throw new DeviceRefused(
      "not_downloaded",
      `${file.shown} is still downloading from iCloud to this Mac. Ask again in a minute.`,
    );
  }
  const stats = await stat(file.real);
  if (!stats.isFile()) throw new DeviceRefused("bad_request", `${file.shown} isn't a file.`);
  const now = await fingerprints.of(file.real, stats);
  if (fingerprint !== null && now !== fingerprint) {
    throw new DeviceRefused("changed", `${file.shown} changed while Atlas read it.`);
  }
  if (offset > stats.size)
    throw new DeviceRefused("bad_request", "That isn't a place in the file.");
  const chunk = Buffer.alloc(Math.min(CHUNK_BYTES, stats.size - offset));
  const opened = await open(file.real, "r");
  try {
    const { bytesRead } = await opened.read(chunk, 0, chunk.length, offset);
    return {
      path: file.shown,
      data: chunk.subarray(0, bytesRead).toString("base64"),
      size: stats.size,
      end: offset + bytesRead >= stats.size,
      fingerprint: now,
      changed: stats.mtimeMs / 1000,
    };
  } finally {
    await opened.close();
  }
}

/** A walk over names under `scopes`, breadth first and bounded, for every word asked: never inside
 * files, hidden folders, apps or Library, nor anywhere off-limits. */
async function walk(
  place: Places,
  scopes: readonly string[],
  asked: (string | null)[],
): Promise<string[]> {
  const wanted = asked.flatMap(wordsOf);
  const found: string[] = [];
  const queue = [...scopes];
  let looked = 0;
  while (looked < MOST_WALKED && found.length <= MOST_LOOKED) {
    const folder = queue.shift();
    if (folder === undefined) break;
    let entries: Dirent[];
    try {
      entries = await readdir(folder, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      looked += 1;
      const at = join(folder, entry.name);
      if (entry.name.startsWith(".") || place.offLimits(at)) continue;
      const name = folded(entry.name);
      if (wanted.every((word) => name.includes(word))) found.push(at);
      if (entry.isDirectory() && !name.endsWith(".app") && at !== place.library) queue.push(at);
    }
  }
  return found;
}

/** A file or folder as it is now, where it really is. */
interface Looked {
  real: string;
  shown: string;
  kind: FoundMacFile["kind"];
  /** Unix seconds. */
  changed: number;
  stats: Stats;
}

export type Places = ReturnType<typeof places>;

/** The Mac's places at one ask: how a path the engine names is followed, shown and checked. */
export function places(ports: AnywherePorts) {
  const offLimits = offLimitsOn(ports.home, ports.atlasFolders(), ports.accountHome);
  return {
    library: join(ports.home, "Library"),
    offLimits,

    /** Where `path` (`~/…`, `/Volumes/…` or absolute) really is, its names matched as
     * `names.ts` does. Refused when it isn't one, is off-limits (as named or where it leads), is
     * in a folder macOS keeps Atlas out of, or isn't there. */
    async resolve(path: string): Promise<Resolved> {
      const named = this.named(path);
      if (offLimits(named)) throw offLimitsRefusal();
      await this.allowedInto([named]);
      let real: string;
      try {
        real = await onDisk(named, (at) => !offLimits(at));
      } catch (error) {
        throw refusalFor(error, path, (at) => this.shown(at));
      }
      if (offLimits(real)) throw offLimitsRefusal();
      return { real, shown: this.shown(real) };
    },

    /** The entry at `path` itself, a link not followed (its folder is): what a change acts on.
     * Refused as `resolve` refuses. */
    async entry(path: string): Promise<Resolved> {
      const named = this.named(path);
      if (named === ports.home || named === ports.volumes) return this.resolve(path);
      const folder = await this.resolve(dirname(named));
      // Refused by its name before it is looked for, so a refusal never tells whether it is there.
      if (offLimits(join(folder.real, basename(named)))) throw offLimitsRefusal();
      let real: string;
      try {
        real = await entryIn(folder.real, basename(named), (at) => !offLimits(at));
      } catch (error) {
        throw refusalFor(error, path, (at) => this.shown(at));
      }
      if (offLimits(real)) throw offLimitsRefusal();
      return { real, shown: this.shown(real) };
    },

    named(path: string): string {
      if (path === "~") return ports.home;
      if (path.startsWith("~/")) return resolve(ports.home, path.slice(2));
      if (path === "/Volumes" || path.startsWith("/Volumes/")) {
        return resolve(ports.volumes, path.slice("/Volumes/".length));
      }
      if (path.startsWith("/")) return resolve(path);
      throw new DeviceRefused("bad_request", "Give a path from ~ (the home folder) or from /.");
    },

    /** `real` as the rep sees it: from `~` under the home folder, from /Volumes on a drive. */
    shown(real: string): string {
      for (const [root, as] of [
        [ports.home, "~"],
        [ports.volumes, "/Volumes"],
      ] as const) {
        const under = relative(root, real);
        if (under === "") return as;
        if (!under.startsWith("..") && !under.startsWith(sep)) return `${as}/${under}`;
      }
      return real;
    },

    /** Refused, naming them, while macOS keeps Atlas out of a folder it guards that `paths` are
     * in or hold, so a folder is never taken for empty because Atlas couldn't see into it. */
    async allowedInto(paths: readonly string[]): Promise<void> {
      const refused: MacFolder[] = [];
      for (const folder of GUARDED) {
        const guarded = join(ports.home, FOLDER_PATHS[folder]);
        const touches = paths.some((path) => isWithin(path, guarded) || isWithin(guarded, path));
        if (touches && (await ports.access(folder)) === "needs_permission") refused.push(folder);
      }
      if (refused.length > 0) {
        throw new DeviceRefused(
          "no_permission",
          `Atlas isn't allowed into ${folderNames(refused)} on this Mac yet. Allow Atlas into` +
            " it in System Settings, Privacy & Security, Files and Folders.",
        );
      }
    },

    /** The file or folder at `path` as it is now, unless it is gone or off-limits. */
    async look(path: string): Promise<Looked | null> {
      try {
        const real = await realpath(path);
        if (offLimits(real)) return null;
        const stats = await stat(real);
        return {
          real,
          shown: this.shown(real),
          kind: kindOf(basename(real), stats.isDirectory()),
          changed: stats.mtimeMs / 1000,
          stats,
        };
      } catch {
        return null;
      }
    },
  };
}

/** Whether `path` is `folder` or inside it. */
export function isWithin(path: string, folder: string): boolean {
  const under = relative(folder, path);
  return under === "" || (!under.startsWith("..") && !under.startsWith(sep));
}

export function offLimitsRefusal(): DeviceRefused {
  return new DeviceRefused(
    "off_limits",
    "That's where this Mac keeps passwords and sign-ins, which Atlas never opens.",
  );
}

function refusalFor(
  error: unknown,
  path: string,
  shown: (real: string) => string = (real) => real,
): DeviceRefused {
  const code = errorCode(error);
  if (code === "ENOENT" || code === "ENOTDIR") {
    return new DeviceRefused("not_found", `${path} isn't on this Mac.${nearest(error, shown)}`);
  }
  if ((code === "EPERM" || code === "EACCES") && path.startsWith("/Volumes/")) {
    return new DeviceRefused(
      "no_permission",
      `macOS doesn't let Atlas onto ${path}. Allow it in System Settings, Privacy & Security,` +
        " Files and Folders, under Atlas: Removable Volumes or Network Volumes.",
    );
  }
  if (code === "EPERM" || code === "EACCES") {
    return new DeviceRefused(
      "no_permission",
      `macOS doesn't let Atlas into ${path}. Give Atlas Full Disk Access in System Settings,` +
        " Privacy & Security.",
    );
  }
  return new DeviceRefused("failed", `Atlas couldn't open ${path}: ${String(error)}`);
}

/** The names nearest a path that isn't there, for the model to try again or tell the user. */
function nearest(error: unknown, shown: (real: string) => string): string {
  if (!(error instanceof NotOnDisk) || error.closest.length === 0) return "";
  const names = error.closest.map((name) => JSON.stringify(name)).join(", ");
  return (
    ` The closest names in ${shown(error.folder)}: ${names}. Use one of these if it is the` +
    " file meant; otherwise tell the user it isn't there."
  );
}

/** `work` over every item, `AT_ONCE` side by side, the answers in the items' order. */
async function eachAtOnce<T, R>(items: readonly T[], work: (item: T) => Promise<R>): Promise<R[]> {
  const answers: R[] = new Array<R>(items.length);
  const queue = items.entries();
  const worker = async () => {
    for (const [index, item] of queue) answers[index] = await work(item);
  };
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, items.length) }, worker));
  return answers;
}
