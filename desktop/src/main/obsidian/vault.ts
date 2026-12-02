// Selected vault identity, path containment and bounded UTF-8 reads shared by note operations.
import { createHash } from "node:crypto";
import { constants, type Stats } from "node:fs";
import { lstat, open, realpath } from "node:fs/promises";
import { isAbsolute, join } from "node:path";
import { recoverNotes } from "./recover";
import { hiddenAttributes } from "./hidden";
import { DeviceRefused } from "../device/asks";
import { errorCode } from "../../shared/narrow";

export interface VaultPorts {
  vault(): string | undefined;
  hidden?(paths: readonly string[]): Promise<boolean>;
}
export const MAX_NOTE_BYTES = 1024 * 1024;
export const SKIP = new Set(["node_modules", "__pycache__", "venv"]);

export async function selectedVault(ports: VaultPorts, expected?: string | null): Promise<string> {
  const path = ports.vault();
  if (!path) throw new DeviceRefused("switched_off", "Connect Obsidian and select a vault first.");
  try {
    const root = await realpath(path);
    if (!(await lstat(root)).isDirectory()) throw new Error("not a folder");
    if (expected && expected !== fingerprint(root))
      throw new DeviceRefused(
        "changed",
        "The selected vault changed. Search or read it again before writing.",
      );
    return root;
  } catch (error) {
    if (error instanceof DeviceRefused) throw error;
    throw new DeviceRefused(
      "no_permission",
      "Atlas can't reach the selected vault. Check its location and folder access.",
    );
  }
}

export function fingerprint(text: string): string {
  return createHash("sha256").update(text).digest("hex");
}

export function noteParts(path: string): string[] {
  const parts = path.split("/");
  if (
    !path ||
    isAbsolute(path) ||
    /[\\:]/.test(path) ||
    path.includes("\0") ||
    !path.toLowerCase().endsWith(".md") ||
    parts.some((part) => !part || part.startsWith(".") || SKIP.has(part))
  ) {
    throw new DeviceRefused(
      "bad_request",
      "Use a vault-relative Markdown path, without hidden folders or parent traversal.",
    );
  }
  return parts;
}

export async function notePath(root: string, path: string, ports: VaultPorts): Promise<string> {
  let current = root;
  const checked = [root];
  for (const part of noteParts(path)) {
    current = join(current, part);
    checked.push(current);
    const info = await lstat(current);
    if (info.isSymbolicLink())
      throw new DeviceRefused("bad_request", "Atlas doesn't follow symlinks in the vault.");
  }
  if (await (ports.hidden ?? hiddenAttributes)(checked))
    throw new DeviceRefused("bad_request", "Atlas doesn't access hidden notes or folders.");
  return current;
}

export interface NoteSnapshot {
  text: string;
  info: Stats;
}

/** Read through a checked descriptor, then verify its path again before reading any bytes. */
export async function readNote(
  root: string,
  path: string,
  ports: VaultPorts,
): Promise<NoteSnapshot> {
  // Recover only after checking the parent chain, even when the public note is absent.
  const parts = noteParts(path);
  let parent = root;
  const parents = [root];
  for (const part of parts.slice(0, -1)) {
    parent = join(parent, part);
    parents.push(parent);
    const info = await lstat(parent);
    if (!info.isDirectory() || info.isSymbolicLink())
      throw new DeviceRefused("bad_request", "Use folders within the selected vault.");
  }
  if (await (ports.hidden ?? hiddenAttributes)(parents))
    throw new DeviceRefused("bad_request", "Atlas doesn't access hidden folders.");
  await recoverNotes(parent);
  const file = await notePath(root, path, ports);
  const expected = await lstat(file);
  return readBounded(file, expected, async () => {
    const checked = await notePath(root, path, ports);
    const present = await lstat(checked);
    if (!sameFile(expected, present))
      throw new DeviceRefused("changed", "The note changed while opening. Read it again.");
  });
}

/** Internal captured originals use the identity already read through the confined public path. */
export async function readBounded(
  path: string,
  expected: Stats,
  validate: () => Promise<void>,
): Promise<NoteSnapshot> {
  try {
    const file = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
    try {
      const info = await file.stat();
      if (!info.isFile() || !sameFile(expected, info))
        throw new DeviceRefused("changed", "The note changed while opening. Read it again.");
      await validate();
      if (info.size > MAX_NOTE_BYTES)
        throw new DeviceRefused("bad_request", "Read a Markdown note of at most 1 MiB.");
      const buffer = Buffer.alloc(MAX_NOTE_BYTES + 1);
      let size = 0;
      while (size < buffer.length) {
        const { bytesRead } = await file.read(buffer, size, buffer.length - size, size);
        if (!bytesRead) break;
        size += bytesRead;
      }
      if (size > MAX_NOTE_BYTES)
        throw new DeviceRefused("bad_request", "Read a Markdown note of at most 1 MiB.");
      const after = await file.stat();
      if (info.mtimeMs !== after.mtimeMs || info.size !== after.size)
        throw new DeviceRefused("changed", "The note changed while reading. Read it again.");
      let text: string;
      try {
        text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
          buffer.subarray(0, size),
        );
      } catch {
        throw new DeviceRefused("bad_request", "Read a UTF-8 Markdown note.");
      }
      return { text, info };
    } finally {
      await file.close();
    }
  } catch (error) {
    if (error instanceof DeviceRefused) throw error;
    const code = errorCode(error);
    throw new DeviceRefused(
      code === "ENOENT" ? "not_found" : "no_permission",
      "Atlas couldn't read that note. Check its path and folder access.",
    );
  }
}

export function sameFile(left: Stats, right: Stats): boolean {
  return left.dev === right.dev && left.ino === right.ino;
}
