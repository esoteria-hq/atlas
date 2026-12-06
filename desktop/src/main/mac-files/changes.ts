// Changing files on this Mac for chat (files.change, files.write), at the rep's request: rename,
// move, copy, trash, make a folder and save a new file, a link changed as itself. Nothing is
// overwritten unless the ask says to replace it, and then what was there goes to the Trash first,
// so every change can be undone from Finder. Never where passwords and sign-ins are kept (nor a
// folder holding one), inside a connected Obsidian vault (its own tools change it), or the home
// folder, its own folders and a drive itself
// (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md).
import type { Dirent } from "node:fs";
import {
  appendFile,
  cp,
  link,
  lstat,
  mkdir,
  readdir,
  rename,
  rm,
  stat,
  unlink,
  writeFile,
} from "node:fs/promises";
import { basename, dirname, extname, join } from "node:path";
import type {
  FilesChangeParams,
  FilesChangeResult,
  FilesWriteParams,
  FilesWriteResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { errorCode, isRecord } from "../../shared/narrow";
import {
  type AnywherePorts,
  isWithin,
  offLimitsRefusal,
  places,
  type Places,
  type Resolved,
} from "./anywhere";

/** The home folder's own folders, which are places to keep files, never files to change. */
const HOME_FOLDERS = [
  "Desktop",
  "Documents",
  "Downloads",
  "Library",
  "Applications",
  "Movies",
  "Music",
  "Pictures",
  "Public",
];

/** The uploads Atlas begins are named in hex (`uuid4().hex`); anything else could be a path. */
const UPLOAD = /^[0-9a-f]{8,64}$/;
/** Entries looked at, at most, for where passwords are kept before moving a folder. */
const MOST_LOOKED = 100_000;

/** Changing files on this Mac, looking through at most `mostLooked` entries of a folder for where
 * passwords are kept before changing it. */
export function macFileChanges(
  ports: AnywherePorts,
  mostLooked = MOST_LOOKED,
): Pick<DeviceHandlers, "files.change" | "files.write"> {
  return {
    "files.change": (params) => change(ports, params, mostLooked),
    "files.write": (params) => write(ports, params),
  };
}

/** A chunk of a new file: kept beside it under a hidden name until the last, which puts it in
 * place under a free name (or over the one there, which goes to the Trash first, when replacing). */
async function write(ports: AnywherePorts, params: FilesWriteParams): Promise<FilesWriteResult> {
  if (!UPLOAD.test(params.upload)) {
    throw new DeviceRefused("bad_request", "That isn't an upload Atlas began.");
  }
  const place = places(ports);
  if (place.offLimits(place.named(params.path))) throw offLimitsRefusal();
  const into = await folder(place, dirname(params.path));
  const name = basename(params.path);
  const wanted = await destination(place, into.real, name);
  changeable(ports, fixedPlaces(ports), wanted);
  const partial = join(into.real, `.${name}.${params.upload}.atlas-partial`);
  const bytes = Buffer.from(params.data, "base64");
  if (params.offset === 0) {
    await dropPartials(into.real, name);
    await writeFile(partial, bytes);
  } else {
    if ((await sizeOf(partial)) !== params.offset) {
      throw new DeviceRefused("bad_request", "A piece of the file went missing: save it again.");
    }
    await appendFile(partial, bytes);
  }
  if (!params.end) return { path: place.shown(wanted), trashed: [] };
  const trashed: string[] = [];
  if (params.replace && (await exists(wanted))) {
    await ports.trash(wanted);
    trashed.push(place.shown(wanted));
  }
  const target = await linkedFree(partial, wanted);
  await unlink(partial);
  return { path: place.shown(target), trashed };
}

/** `staged` linked in as `wanted`, or `wanted` with " 2", " 3", … before its extension: the first
 * name not taken at that moment, since a link never replaces a file that appeared meanwhile. */
async function linkedFree(staged: string, wanted: string): Promise<string> {
  const extension = extname(wanted);
  const stem = wanted.slice(0, wanted.length - extension.length);
  for (let n = 1; ; n += 1) {
    const name = n === 1 ? wanted : `${stem} ${n}${extension}`;
    try {
      await link(staged, name);
      return name;
    } catch (error) {
      if (!isRecord(error) || error.code !== "EEXIST") throw error;
    }
  }
}

/** Leftovers of earlier saves of `name` in `folder`, from a line that dropped mid-file. */
async function dropPartials(folder: string, name: string): Promise<void> {
  const leftover = new RegExp(`^\\.${escaped(name)}\\.[^./]+\\.atlas-partial$`);
  for (const entry of await readdir(folder)) {
    if (leftover.test(entry)) await rm(join(folder, entry), { force: true });
  }
}

function escaped(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

async function sizeOf(path: string): Promise<number | null> {
  try {
    return (await stat(path)).size;
  } catch {
    return null;
  }
}

async function change(
  ports: AnywherePorts,
  params: FilesChangeParams,
  mostLooked: number,
): Promise<FilesChangeResult> {
  const place = places(ports);
  const fixed = fixedPlaces(ports);
  const guard = (at: Resolved | string) =>
    changeable(ports, fixed, typeof at === "string" ? at : at.real);
  if (params.action === "make_folder") {
    const parent = await folder(place, params.path);
    guard(join(parent.real, "_"));
    const made = await destination(place, parent.real, params.name);
    await mkdir(made);
    return { path: place.shown(made), trashed: [] };
  }
  const source = await place.entry(params.path);
  guard(source);
  const why = await whyLeftAsIs(place, source.real, mostLooked);
  if (why) throw refusal(why, source.shown, mostLooked);
  if (params.action === "trash") {
    await ports.trash(source.real);
    return { path: source.shown, trashed: [source.shown] };
  }
  const into =
    params.action === "rename" ? dirname(source.real) : (await folder(place, params.to)).real;
  const name = params.action === "rename" ? params.name : (params.name ?? basename(source.real));
  const target = await destination(place, into, name);
  guard(target);
  if (target === source.real) {
    throw new DeviceRefused("bad_request", `${source.shown} is already there.`);
  }
  const trashed: string[] = [];
  if (await exists(target)) {
    if (!params.replace) {
      throw new DeviceRefused("exists", `${place.shown(into)} already holds ${basename(target)}.`);
    }
    await ports.trash(target);
    trashed.push(place.shown(target));
  }
  if (params.action === "copy") {
    await cp(source.real, target, { recursive: true, errorOnExist: true, force: false });
  } else {
    await moved(ports, source.real, target);
  }
  return { path: place.shown(target), trashed };
}

/** Rename, or across drives copy then trash the original, so it is never lost on the way. A file
 * is linked in first, so one that appeared at `to` meanwhile is never replaced. */
async function moved(ports: AnywherePorts, from: string, to: string): Promise<void> {
  try {
    if ((await lstat(from)).isFile()) {
      await link(from, to);
      await unlink(from);
    } else {
      await rename(from, to);
    }
  } catch (error) {
    const code = errorCode(error);
    if (code === "EEXIST") {
      throw new DeviceRefused("exists", `${basename(to)} appeared there meanwhile: Atlas left it.`);
    }
    if (code !== "EXDEV") throw error;
    await cp(from, to, { recursive: true, errorOnExist: true, force: false });
    await ports.trash(from);
  }
}

async function folder(place: Places, path: string | null): Promise<Resolved> {
  if (path === null) throw new DeviceRefused("bad_request", "Say which folder it goes into.");
  const found = await place.resolve(path);
  if (!(await stat(found.real)).isDirectory()) {
    throw new DeviceRefused("bad_request", `${found.shown} isn't a folder.`);
  }
  return found;
}

/** Where `name` would be in the folder `into`: a plain name, never a path, and not off-limits. */
async function destination(place: Places, into: string, name: string | null): Promise<string> {
  if (!name || name === "." || name === ".." || name.includes("/") || name.includes("\0")) {
    throw new DeviceRefused("bad_request", "Give a name for it, not a path.");
  }
  const target = join(into, name);
  if (place.offLimits(target)) throw offLimitsRefusal();
  return target;
}

/** Refused for a fixed place or anywhere in a connected Obsidian vault. */
function changeable(ports: AnywherePorts, fixed: Set<string>, real: string): void {
  const drive = dirname(real).toLowerCase() === ports.volumes.toLowerCase();
  if (drive || fixed.has(real.toLowerCase())) {
    throw new DeviceRefused(
      "bad_request",
      "That's one of the Mac's own folders, a place to keep files: Atlas changes what is in it.",
    );
  }
  if (ports.vaults().some((vault) => isWithin(real, vault))) {
    throw new DeviceRefused(
      "bad_request",
      "That's in an Obsidian vault on this Mac: change it with the Obsidian tools.",
    );
  }
}

function fixedPlaces(ports: AnywherePorts): Set<string> {
  return new Set(
    ["/", ports.home, ports.volumes, ...HOME_FOLDERS.map((name) => join(ports.home, name))].map(
      (path) => path.toLowerCase(),
    ),
  );
}

/** Why an entry isn't changed: it holds where passwords and sign-ins are kept, or it is a folder
 * that couldn't be checked for one: too big to look through, one it can't read, or holding one it
 * can't read. */
type Unchanged = "holds_secrets" | "too_big" | "unreadable" | "holds_unreadable";

function refusal(why: Unchanged, shown: string, mostLooked: number): DeviceRefused {
  switch (why) {
    case "holds_secrets":
      return new DeviceRefused(
        "off_limits",
        `${shown} holds where passwords and sign-ins are kept, which Atlas never moves.`,
      );
    case "too_big":
      return new DeviceRefused(
        "bad_request",
        `${shown} holds more than ${mostLooked.toLocaleString("en-US")} files and folders, too` +
          " many for Atlas to check for where passwords and sign-ins are kept, so Atlas left it" +
          " as it was.",
      );
    case "unreadable":
      return new DeviceRefused(
        "bad_request",
        `Atlas can't look inside ${shown}, so Atlas can't check it for where passwords and` +
          " sign-ins are kept and left it as it was.",
      );
    case "holds_unreadable":
      return new DeviceRefused(
        "bad_request",
        `${shown} holds a folder Atlas can't look inside, so Atlas can't check it for where` +
          " passwords and sign-ins are kept and left it as it was.",
      );
    default: {
      const _exhaustive: never = why;
      return _exhaustive;
    }
  }
}

/** Why the entry at `real` isn't changed, or null when it can be. Links are never followed. */
async function whyLeftAsIs(
  place: Places,
  real: string,
  mostLooked: number,
): Promise<Unchanged | null> {
  if (!(await lstat(real)).isDirectory()) return null;
  const queue = [real];
  let looked = 0;
  for (let folder = queue.shift(); folder !== undefined; folder = queue.shift()) {
    let entries: Dirent[];
    try {
      entries = await readdir(folder, { withFileTypes: true });
    } catch {
      return folder === real ? "unreadable" : "holds_unreadable";
    }
    for (const entry of entries) {
      looked += 1;
      if (looked > mostLooked) return "too_big";
      const at = join(folder, entry.name);
      if (place.offLimits(at)) return "holds_secrets";
      if (entry.isDirectory()) queue.push(at);
    }
  }
  return null;
}

async function exists(path: string): Promise<boolean> {
  try {
    await lstat(path);
    return true;
  } catch {
    return false;
  }
}
