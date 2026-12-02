// Vault-confined Markdown creation and optimistic, serialized edits that preserve other content.
import { randomUUID } from "node:crypto";
import { lstat, mkdir, unlink } from "node:fs/promises";
import { dirname, join } from "node:path";
import type { ObsidianWriteParams, ObsidianWriteResult } from "../../contract/generated";
import { DeviceRefused } from "../device/asks";
import { errorCode, isRecord } from "../../shared/narrow";
import {
  fingerprint,
  MAX_NOTE_BYTES,
  noteParts,
  notePath,
  readNote,
  selectedVault,
  type VaultPorts,
} from "./vault";
import { createChecked } from "./create";
import { commitNote } from "./commit";
import { hiddenAttributes } from "./hidden";

/** Create without clobbering; updates require a read fingerprint and preserve newer saves. */
export async function writeNote(
  ports: VaultPorts,
  params: ObsidianWriteParams,
): Promise<ObsidianWriteResult> {
  const { path, vault_id, operation, text, fingerprint: expected } = params;
  if (!vault_id || typeof text !== "string" || !["create", "append", "edit"].includes(operation))
    throw new DeviceRefused("bad_request", "Give a vault and a supported note operation.");
  const root = await selectedVault(ports, vault_id);
  const parts = noteParts(path);
  try {
    if (operation === "create") {
      await parentFolders(root, parts.slice(0, -1), ports, true);
      const file = join(root, ...parts);
      await selectedVault(ports, vault_id);
      checkSize(text);
      await createChecked(file, text, 0o600, async () => {
        await selectedVault(ports, vault_id);
        await parentFolders(root, parts.slice(0, -1), ports, false);
        await notePath(root, path, ports);
      });
      return { vault_id, path, fingerprint: fingerprint(text) };
    }
    if (!expected)
      throw new DeviceRefused(
        "bad_request",
        "Read this note first and use its fingerprint for the edit.",
      );
    const original = await readNote(root, path, ports);
    const current = original.text;
    if (fingerprint(current) !== expected)
      throw new DeviceRefused(
        "changed",
        "The note changed since it was read. Read it again before editing.",
      );
    const next = changedText(current, params);
    checkSize(next);
    const file = await notePath(root, path, ports);
    const mode = original.info.mode & 0o777;
    const staged = join(dirname(file), `.atlas-${randomUUID()}.tmp`);
    try {
      await createChecked(staged, next, mode, async () => {
        await selectedVault(ports, vault_id);
        await parentFolders(root, parts.slice(0, -1), ports, false);
      });
      await commitNote(file, staged, original, expected, async () => {
        await selectedVault(ports, vault_id);
        await parentFolders(root, parts.slice(0, -1), ports, false);
      });
    } finally {
      await unlink(staged).catch(() => undefined);
    }
    return { vault_id, path, fingerprint: fingerprint(next) };
  } catch (error) {
    if (error instanceof DeviceRefused) throw error;
    const code = errorCode(error);
    if (code === "EEXIST")
      throw new DeviceRefused(
        "bad_request",
        "That note already exists; read it before making a targeted edit.",
      );
    throw new DeviceRefused(
      "no_permission",
      "Atlas couldn't write that note. Check the vault's location and folder access.",
    );
  }
}

function changedText(current: string, params: ObsidianWriteParams): string {
  if (params.operation === "append") return current + params.text;
  const old = params.old_text;
  if (!old || current.split(old).length !== 2)
    throw new DeviceRefused(
      "changed",
      "The edit must match exactly one nonempty passage. Read the note and use more context.",
    );
  return current.replace(old, () => params.text);
}

function checkSize(text: string): void {
  if (Buffer.byteLength(text, "utf8") > MAX_NOTE_BYTES)
    throw new DeviceRefused("bad_request", "Keep a Markdown note within 1 MiB.");
}

async function parentFolders(
  root: string,
  parts: string[],
  ports: VaultPorts,
  create: boolean,
): Promise<void> {
  let folder = root;
  const checked = [root];
  const proposed = [root];
  let proposedFolder = root;
  for (const part of parts) {
    proposedFolder = join(proposedFolder, part);
    proposed.push(proposedFolder);
  }
  if (await (ports.hidden ?? hiddenAttributes)(proposed))
    throw new DeviceRefused("bad_request", "Atlas doesn't write hidden notes or folders.");
  for (const part of parts) {
    folder = join(folder, part);
    try {
      if (create) await mkdir(folder);
    } catch (error) {
      if (!isRecord(error) || error.code !== "EEXIST") throw error;
    }
    checked.push(folder);
    const info = await lstat(folder);
    if (!info.isDirectory() || info.isSymbolicLink())
      throw new DeviceRefused(
        "bad_request",
        "Use folders within the selected vault, without symlinks.",
      );
  }
  if (await (ports.hidden ?? hiddenAttributes)(checked))
    throw new DeviceRefused("bad_request", "Atlas doesn't write hidden notes or folders.");
}
