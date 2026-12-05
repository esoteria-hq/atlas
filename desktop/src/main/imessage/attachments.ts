// A text's files (FetchIMessageAttachment): listed on each text read
// whole, and read a chunk at a time from Messages' own folder (~/Library/Messages/Attachments)
// alone, the real path checked there, at most 100 MiB, a HEIC or HEIF picture made a JPEG with
// `sips` once, in a folder of its own, deleted once the JPEG is read to its end.
import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, open as openFile, realpath, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, extname, isAbsolute, join, relative, sep } from "node:path";
import type { DatabaseSync } from "node:sqlite";
import { promisify } from "node:util";
import type { ImessageAttachment } from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { isStringOrNull } from "../../shared/narrow";
import { reading } from "./messages";

const CHUNK = 1_048_576;
export const MOST_BYTES = 100 * 1024 * 1024;

export interface FilePorts {
  open(): DatabaseSync;
  /** The user's home folder, where Messages' paths start (`~/…`). */
  home: string;
  /** Write a JPEG of the picture at `from` to `to`. */
  toJpeg(from: string, to: string): Promise<void>;
}

const sips = promisify(execFile);

/** A JPEG of a HEIC picture, through macOS's own `sips`. */
export const sipsToJpeg = async (from: string, to: string): Promise<void> => {
  await sips("/usr/bin/sips", ["-s", "format", "jpeg", from, "--out", to], {
    timeout: 30_000,
    windowsHide: true,
  });
};

/** The columns of attachment this Messages has beyond its guid and path. */
function attachmentColumns(db: DatabaseSync): string {
  const has = new Set(
    db
      .prepare("SELECT name FROM pragma_table_info('attachment')")
      .all()
      .flatMap((row) => (typeof row.name === "string" ? [row.name] : [])),
  );
  const or = (column: string, as: string) =>
    (has.has(column) ? `a.${column}` : "NULL") + ` AS ${as}`;
  return [or("transfer_name", "name"), or("mime_type", "mime"), or("total_bytes", "bytes")].join(
    ", ",
  );
}

/** The files each of the texts `ids` (Messages' rows) carries, by that row. */
export function attachmentsOf(
  db: DatabaseSync,
  ids: readonly number[],
  home: string,
): Map<number, ImessageAttachment[]> {
  const files = new Map<number, ImessageAttachment[]>();
  if (!ids.length) return files;
  const rows = db
    .prepare(
      `SELECT maj.message_id AS message, a.guid AS guid, a.filename AS filename,
        ${attachmentColumns(db)}
       FROM message_attachment_join maj JOIN attachment a ON a.ROWID = maj.attachment_id
       WHERE maj.message_id IN (${ids.map(() => "?").join(", ")}) ORDER BY a.ROWID`,
    )
    .all(...ids);
  for (const row of rows) {
    const { message, guid, filename, name, mime, bytes } = row;
    if (
      typeof message !== "number" ||
      typeof guid !== "string" ||
      !isStringOrNull(filename) ||
      !isStringOrNull(name) ||
      !isStringOrNull(mime)
    )
      continue;
    const size =
      typeof bytes === "number" ? bytes : typeof bytes === "bigint" ? Number(bytes) : null;
    const file: ImessageAttachment = {
      id: guid,
      name: name || (filename ? basename(filename) : "file"),
      ...(mime ? { mime } : {}),
      ...(size ? { bytes: size } : {}),
      downloaded: !!filename && existsSync(expanded(filename, home)),
    };
    files.set(message, [...(files.get(message) ?? []), file]);
  }
  return files;
}

const ONE = `
  SELECT a.filename AS filename, a.transfer_name AS name, a.mime_type AS mime
  FROM message m
  JOIN message_attachment_join maj ON maj.message_id = m.ROWID
  JOIN attachment a ON a.ROWID = maj.attachment_id
  WHERE m.guid = ? AND a.guid = ?`;

/** How many HEIC pictures' JPEGs are kept while their chunks are read; the oldest goes first. */
const KEPT_JPEGS = 4;

export function textFiles(ports: FilePorts): Pick<DeviceHandlers, "imessage.attachment"> {
  // Each HEIC picture's JPEG by its attachment, made once and kept until it is read to its end.
  const jpegs = new Map<string, Promise<string>>();
  const letGo = async (attachment: string) => {
    const kept = jpegs.get(attachment);
    jpegs.delete(attachment);
    const jpeg = await kept?.catch(() => null);
    if (jpeg) await rm(dirname(jpeg), { recursive: true, force: true });
  };
  const jpegOf = (attachment: string, real: string): Promise<string> => {
    const kept = jpegs.get(attachment);
    if (kept) return kept;
    const made = (async () => {
      const folder = await mkdtemp(join(tmpdir(), "atlas-heic-"));
      const jpeg = join(folder, "picture.jpg");
      try {
        await ports.toJpeg(real, jpeg);
      } catch (error) {
        await rm(folder, { recursive: true, force: true });
        throw error;
      }
      return jpeg;
    })();
    jpegs.set(attachment, made);
    made.catch(() => jpegs.delete(attachment));
    const oldest = jpegs.size > KEPT_JPEGS ? jpegs.keys().next().value : undefined;
    if (oldest !== undefined) void letGo(oldest);
    return made;
  };
  return {
    "imessage.attachment": async ({ message, attachment, offset }) => {
      const row = reading(ports, (db) => db.prepare(ONE).get(message, attachment));
      if (!row || typeof row.filename !== "string" || !isStringOrNull(row.name))
        throw new DeviceRefused("not_found", "Messages has no such file for that text.");
      const real = await inMessagesFolder(expanded(row.filename, ports.home), ports.home);
      const mime = isStringOrNull(row.mime) ? row.mime : null;
      const name = row.name || basename(real);
      if (!isHeic(real, mime)) return chunk(real, name, mime, offset);
      const shown = `${basename(name, extname(name))}.jpg`;
      const read = await chunk(await jpegOf(attachment, real), shown, "image/jpeg", offset);
      if (read.end) await letGo(attachment);
      return read;
    },
  };
}

/** `path` where it really is, refused unless a regular file inside Messages' folder and within
 * the most Atlas reads. */
async function inMessagesFolder(path: string, home: string): Promise<string> {
  let real: string;
  let folder: string;
  try {
    real = await realpath(path);
    folder = await realpath(join(home, "Library", "Messages", "Attachments"));
  } catch {
    throw new DeviceRefused(
      "not_downloaded",
      "Messages doesn't have that file on this Mac: it may still be in iCloud.",
    );
  }
  const within = relative(folder, real);
  if (!within || within.split(sep)[0] === ".." || isAbsolute(within))
    throw new DeviceRefused("off_limits", "That file isn't in Messages' own folder.");
  const info = await stat(real);
  if (!info.isFile()) throw new DeviceRefused("not_found", "Messages has no such file.");
  if (info.size > MOST_BYTES)
    throw new DeviceRefused("bad_request", "That file is over 100 MB, more than Atlas reads.");
  return real;
}

async function chunk(path: string, name: string, mime: string | null, offset: number) {
  const file = await openFile(path, "r");
  try {
    const { size } = await file.stat();
    const length = Math.max(0, Math.min(CHUNK, size - offset));
    const buffer = Buffer.alloc(length);
    if (length) await file.read(buffer, 0, length, offset);
    return { name, mime, data: buffer.toString("base64"), size, end: offset + length >= size };
  } finally {
    await file.close();
  }
}

const isHeic = (path: string, mime: string | null) =>
  /\.hei[cf]$/i.test(path) || mime === "image/heic" || mime === "image/heif";

/** A path as Messages writes it, `~/…`, from the home folder. */
function expanded(path: string, home: string): string {
  return path.startsWith("~/") ? join(home, path.slice(2)) : path;
}
