// The files an approved text carries, staged on this Mac where Messages sends them from: Atlas's own
// folder in Messages' attachments (~/Library/Messages/Attachments/Atlas/<card>/<name>). Messages is
// sandboxed and fails a file anywhere else as Not Delivered, so nothing is written, or sent, from
// anywhere else: a card's folder is a plain folder there, never a link out, and each file a regular
// file, its name made safe (no folders, no leading dot), its chunks kept under a hidden name until
// the last puts it in place. Staged copies stay, since the conversation points at them. Pattern
// source: imsg (MIT, openclaw/imsg): copy into Messages' attachments, then check chat.db.
import { appendFile, lstat, mkdir, rename, rm, writeFile } from "node:fs/promises";
import { extname, join } from "node:path";
import type { ImessageStageParams, ImessageStageResult } from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";

/** Atlas's own folder in Messages' attachments, in the home folder `home`. */
export const atlasAttachments = (home: string): string =>
  join(home, "Library", "Messages", "Attachments", "Atlas");

export interface StagePorts {
  /** Atlas's own folder in Messages' attachments. */
  folder: string;
}

/** A card's id is hex (`uuid4().hex`); anything else could be a path. */
const CARD = /^[0-9a-f]{8,64}$/;
/** A name's most bytes, leaving room for its hidden partial's beside it within macOS's 255. */
const MOST_NAME_BYTES = 200;

const NO_PERMISSION =
  "Atlas can't put files in Messages' attachments on this Mac yet. Turn on Atlas in" +
  " System Settings, Privacy & Security, Full Disk Access, then reopen Atlas.";

export function textStager(ports: StagePorts): Pick<DeviceHandlers, "imessage.stage"> {
  return {
    "imessage.stage": (params) =>
      stage(ports.folder, params).catch((error: NodeJS.ErrnoException) => {
        // macOS keeps ~/Library/Messages behind Full Disk Access, as it does chat.db.
        if (error.code === "EPERM" || error.code === "EACCES") {
          throw new DeviceRefused("no_permission", NO_PERMISSION);
        }
        throw error;
      }),
  };
}

async function stage(root: string, params: ImessageStageParams): Promise<ImessageStageResult> {
  if (!CARD.test(params.card)) {
    throw new DeviceRefused("bad_request", "That isn't a card Atlas made.");
  }
  const folder = join(root, params.card);
  await mkdir(root, { recursive: true });
  await plainFolder(root);
  await mkdir(folder).catch((error: NodeJS.ErrnoException) => {
    if (error.code !== "EEXIST") throw error;
  });
  await plainFolder(folder);
  const name = safeName(params.name);
  const target = join(folder, name);
  const partial = join(folder, `.${name}.atlas-partial`);
  const bytes = Buffer.from(params.data, "base64");
  if (params.offset === 0) {
    await rm(partial, { force: true });
    // Never through a link someone left at the partial's name.
    await writeFile(partial, bytes, { flag: "wx" });
  } else {
    const sofar = await lstat(partial).catch(() => null);
    if (!sofar?.isFile() || sofar.size !== params.offset) {
      throw new DeviceRefused("bad_request", "A piece of the file went missing: stage it again.");
    }
    await appendFile(partial, bytes);
  }
  if (params.end) {
    const there = await lstat(target).catch(() => null);
    if (there?.isDirectory()) {
      throw new DeviceRefused("bad_request", `A folder is where ${name} would go.`);
    }
    await rename(partial, target);
  }
  return { path: target };
}

/** Refused for a link (to a folder elsewhere) or a file where a folder of Atlas's should be. */
async function plainFolder(path: string): Promise<void> {
  if (!(await lstat(path)).isDirectory()) {
    throw new DeviceRefused(
      "bad_request",
      "Atlas's folder in Messages' attachments isn't a plain folder, so nothing was put there.",
    );
  }
}

/** `name` as a file's name and nothing else: folders' slashes and colons, control characters and
 * runs of dots replaced, no leading dot or space, at most MOST_NAME_BYTES with its extension. */
export function safeName(name: string): string {
  const plain = name
    .replace(/[/\\:\p{Cc}]/gu, "_")
    .replace(/\.{2,}/g, ".")
    .replace(/^[.\s]+/, "")
    .trim();
  return fitted(plain || "file");
}

function fitted(name: string): string {
  if (Buffer.byteLength(name) <= MOST_NAME_BYTES) return name;
  const extension = extname(name);
  const kept = Buffer.byteLength(extension) <= 32 ? extension : "";
  const stem = Array.from(name.slice(0, name.length - extension.length));
  while (stem.length > 0 && Buffer.byteLength(stem.join("") + kept) > MOST_NAME_BYTES) stem.pop();
  return stem.join("") + kept;
}
