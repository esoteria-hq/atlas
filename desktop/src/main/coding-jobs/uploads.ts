// The files a coding job on this Mac is handed with a turn (the engine's `attachments`),
// put where the cloud computer puts them
// (cloud_computer/cloud_computer/coding_files.py): in the job's repository under `uploads/`, never
// over a file there, which its git is told to leave out through the app's own list of what its
// commits leave out (`EXCLUDES`, never the repository's `info/exclude`, which a side copy of a
// Project folder shares with the user's checkout), and listed in the turn's prompt. Nothing
// lands outside the repository: a name is only ever a plain file name there, and no folder on the
// way may be a link (a cloned repository or its coding agent may have put one there).
import {
  closeSync,
  constants,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  writeSync,
} from "node:fs";
import { join } from "node:path";
import type { CodingAttachment } from "../../contract/generated";
import { ARTIFACTS } from "./progress";

export const UPLOADS = "uploads";

/** The pictures a coding agent is shown as images, by their file's extension. */
export const IMAGE_TYPES: Record<string, string> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
};

/** A turn's files weren't handed over, its message saying why in the user's words: a folder on
 * the way, or the app's list of what commits leave out, isn't the job's own, or `uploads/` holds
 * too many alike. */
export class NotHanded extends Error {}

/** An attachment in the repository: its path there, and whether it is a picture. */
export interface Handed {
  path: string;
  image: boolean;
}

/** Writes each attachment into the repository's `uploads/`, under its plain name or, when that is
 * taken, `name-2` on, and has git leave that folder and `atlas-artifacts/` (where the coding agent
 * saves what it shows) out of commits (`excludes`); throws when a folder on the way is a link or
 * not a folder. */
export function deliver(
  repository: string,
  excludes: string,
  attached: CodingAttachment[],
): Handed[] {
  leaveOut(excludes, [`/${UPLOADS}/`, `/${ARTIFACTS}/`]);
  if (attached.length === 0) return [];
  const folder = ownFolder(repository, [UPLOADS]);
  return attached.map((each) => {
    const name = newFile(folder, plainName(each.name), Buffer.from(each.data, "base64"));
    return { path: `${UPLOADS}/${name}`, image: each.image ?? false };
  });
}

/** `prompt` with the attachments it came with listed for the coding agent. */
export function told(prompt: string, handed: Handed[]): string {
  if (handed.length === 0) return prompt;
  const listed = handed
    .map((each) => `- ${each.path}${each.image ? " (an image: open it to look at it)" : ""}`)
    .join("\n");
  return `${prompt}\n\nAttached for this, in the repository's ${UPLOADS}/ folder (git leaves it out of your commits):\n${listed}`;
}

/** The folder `parts` under `root`, made as needed; throws when one of them is a link or a file,
 * so nothing written there can land outside `root`. */
export function ownFolder(root: string, parts: string[]): string {
  let at = root;
  for (const part of ["", ...parts]) {
    at = part ? join(at, part) : at;
    const found = lstatOrNull(at);
    if (found === null) mkdirSync(at, { mode: 0o700 });
    else if (found.isSymbolicLink() || !found.isDirectory()) {
      throw new NotHanded(
        `${parts.join("/") || "The repository"} isn't a folder of the job's own.`,
      );
    }
  }
  return at;
}

/** Has the job's git leave `lines` out of commits: added to `file`, the app's list of them in the
 * job's folder (`EXCLUDES`), opened never through a link. */
export function leaveOut(file: string, lines: string[]): void {
  const flags = constants.O_RDWR | constants.O_APPEND | constants.O_CREAT | constants.O_NOFOLLOW;
  let fd: number;
  try {
    fd = openSync(file, flags, 0o600);
  } catch {
    throw new NotHanded("The job's list of what its commits leave out isn't its own.");
  }
  try {
    const there = readFileSync(fd, "utf8").split("\n");
    const missing = lines.filter((line) => !there.includes(line));
    if (missing.length) writeSync(fd, missing.map((line) => `\n${line}\n`).join(""));
  } finally {
    closeSync(fd);
  }
}

/** The last part of `name`, with no leading dots or control characters. */
function plainName(name: string): string {
  const last = name.split(/[/\\]/).pop() ?? "";
  // eslint-disable-next-line no-control-regex -- control characters are what it removes
  const plain = last.replace(/[\u0000-\u001f\u007f]/g, "").replace(/^\.+/, "");
  return plain || "file";
}

/** `content` as a new file in `folder`, named `name` or, when that is taken, `name-2` on. */
function newFile(folder: string, name: string, content: Buffer): string {
  const dot = name.lastIndexOf(".");
  const [stem, suffix] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ""];
  const flags = constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | constants.O_NOFOLLOW;
  for (let number = 1; number < 1000; number++) {
    const chosen = number === 1 ? name : `${stem}-${number}${suffix}`;
    let fd: number;
    try {
      fd = openSync(join(folder, chosen), flags, 0o600);
    } catch (error) {
      if (isExists(error)) continue;
      throw error;
    }
    try {
      writeSync(fd, content);
    } finally {
      closeSync(fd);
    }
    return chosen;
  }
  throw new NotHanded(`${UPLOADS}/ already holds too many files named like ${name}.`);
}

function lstatOrNull(path: string) {
  try {
    return lstatSync(path);
  } catch {
    return null;
  }
}

function isExists(error: unknown): boolean {
  return error instanceof Error && "code" in error && error.code === "EEXIST";
}
