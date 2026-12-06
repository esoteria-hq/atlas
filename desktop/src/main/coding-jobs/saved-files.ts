// A coding job's screenshots and recordings for the window's file cards on a computer with no
// Files anywhere (Linux), and for the website's through the engine (`coding.artifact`): what a job
// saved in its repository's `atlas-artifacts/` (`progress.ts`) is shown, read and opened, and
// nothing else. The job writes that folder from inside its box, so a link it made there, for a
// file or for a folder on the way, is never followed out of it.
import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { open, realpath, stat } from "node:fs/promises";
import { extname, join } from "node:path";
import type { FilesOpenParams, FilesReadParams, FilesReadResult } from "../../contract/generated";
import type { MacFileBytes, MacFileHere } from "../../preload/bridge";
import { kindOf } from "../../shared/mac-file-kinds";
import { DeviceRefused } from "../device/asks";
import { CHUNK_BYTES, MOST_PREVIEWED } from "../mac-files/anywhere";
import { ARTIFACTS, IMAGES, VIDEOS } from "./progress";
import { CODING_JOBS_FOLDER } from "./jobs";

const SAVED = new RegExp(`^~/${CODING_JOBS_FOLDER}/(job-[0-9a-f]+)/repo/${ARTIFACTS}/([^/]+)$`);

export interface SavedFiles {
  /** The file at `path` when a job saved it; null otherwise. */
  here(path: string): Promise<MacFileHere | null>;
  /** Its bytes, when it is no more than a preview takes. */
  read(path: string): Promise<MacFileBytes | null>;
  /** Whether it opened on the screen. */
  open(path: string, how: FilesOpenParams["how"]): Promise<boolean>;
  /** Up to `CHUNK_BYTES` of it from `offset`, as files.read answers; refused as `not_found` when
   * no job saved it, and as `changed` once it no longer matches `fingerprint`. */
  chunk(params: FilesReadParams): Promise<FilesReadResult>;
}

/** `home`: the user's home folder, `~` in the paths a card names; `show`: puts a file on the
 * screen, in its own app or shown in its folder. */
export function savedFiles(
  home: string,
  show: (real: string, how: FilesOpenParams["how"]) => Promise<void>,
): SavedFiles {
  /** The file `path` names as the job saved it, opened, or null. */
  const opened = async (path: string) => {
    const [, job, name] = SAVED.exec(path) ?? [];
    if (!job || !name || name.startsWith(".")) return null;
    const suffix = extname(name).toLowerCase();
    if (!IMAGES.has(suffix) && !VIDEOS.has(suffix)) return null;
    let real: string;
    try {
      real = join(await realpath(join(home, CODING_JOBS_FOLDER)), job, "repo", ARTIFACTS, name);
    } catch {
      return null;
    }
    // A named pipe the job left here would hold a plain open, and a thread of the app's with it,
    // until something wrote to it.
    const handle = await open(
      real,
      constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
    ).catch(() => null);
    if (!handle) return null;
    try {
      const stats = await handle.stat();
      // The same file still at the place it was looked for, with no link on the way, and no
      // second name elsewhere.
      const there = (await realpath(real)) === real ? await stat(real) : null;
      const same = there?.ino === stats.ino && there.dev === stats.dev;
      if (same && stats.isFile() && stats.nlink === 1)
        return { handle, real, name, size: stats.size, changed: stats.mtimeMs / 1000 };
    } catch {
      // Gone or moved while it was looked at.
    }
    await handle.close();
    return null;
  };
  return {
    here: async (path) => {
      const file = await opened(path);
      if (!file) return null;
      await file.handle.close();
      return {
        path,
        name: file.name,
        folder: path.slice(0, path.lastIndexOf("/")),
        kind: kindOf(file.name, false),
        size: file.size,
      };
    },
    read: async (path) => {
      const file = await opened(path);
      if (!file) return null;
      try {
        if (file.size > MOST_PREVIEWED) return null;
        const data = await file.handle.readFile();
        return { name: file.name, size: data.length, data: new Uint8Array(data) };
      } finally {
        await file.handle.close();
      }
    },
    open: async (path, how) => {
      const file = await opened(path);
      if (!file) return false;
      await file.handle.close();
      try {
        await show(file.real, how);
        return true;
      } catch {
        return false;
      }
    },
    chunk: async ({ path, fingerprint, offset }) => {
      const file = await opened(path);
      if (!file) {
        throw new DeviceRefused(
          "not_found",
          `${path} isn't a screenshot or recording a coding job saved on this computer.`,
        );
      }
      try {
        const hash = createHash("sha256");
        const piece = Buffer.alloc(CHUNK_BYTES);
        for (let at = 0, got = -1; got !== 0; at += got) {
          got = (await file.handle.read(piece, 0, piece.length, at)).bytesRead;
          hash.update(piece.subarray(0, got));
        }
        const now = hash.digest("hex");
        if (fingerprint !== null && now !== fingerprint)
          throw new DeviceRefused("changed", `${file.name} changed while Atlas read it.`);
        if (offset > file.size)
          throw new DeviceRefused("bad_request", "That isn't a place in the file.");
        const bytes = Buffer.alloc(Math.min(CHUNK_BYTES, file.size - offset));
        const { bytesRead } = await file.handle.read(bytes, 0, bytes.length, offset);
        return {
          path,
          data: bytes.subarray(0, bytesRead).toString("base64"),
          size: file.size,
          end: offset + bytesRead >= file.size,
          fingerprint: now,
          changed: file.changed,
        };
      } finally {
        await file.handle.close();
      }
    },
  };
}
