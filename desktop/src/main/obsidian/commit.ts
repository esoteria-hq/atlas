// Capture the actual original before publication; publish or restore without clobbering a rep save.
import { link, lstat, rename, unlink } from "node:fs/promises";
import { basename } from "node:path";
import { createChecked } from "./create";
import { DeviceRefused } from "../device/asks";
import { isRecord } from "../../shared/narrow";
import { fingerprint, readBounded, type NoteSnapshot } from "./vault";

/** Only publish if the captured original still matches; newer files at the public path win. */
export async function commitNote(
  file: string,
  staged: string,
  original: NoteSnapshot,
  expected: string,
  validate: () => Promise<void>,
): Promise<void> {
  const captured = staged + ".original";
  const trial = staged + ".publish";
  // Require atomic no-clobber publication before moving the original on this filesystem.
  await link(staged, trial);
  await unlink(trial);
  await validate();
  const journal = staged + ".journal";
  await createChecked(journal, JSON.stringify(basename(file)), 0o600, validate);
  await rename(file, captured);
  let published = false;
  try {
    const saved = await readBounded(captured, original.info, validate);
    if (fingerprint(saved.text) !== expected)
      throw new DeviceRefused("changed", "The note changed while editing. Read it again.");
    await validate();
    await link(staged, file);
    published = true;
  } catch (error) {
    await restore(file, captured);
    await unlink(journal);
    if (isRecord(error) && error.code === "EEXIST")
      throw new DeviceRefused(
        "changed",
        "The note changed on this Mac while Atlas edited it. The change made on the Mac was kept.",
      );
    throw error;
  } finally {
    if (published) {
      await unlink(captured);
      await unlink(journal);
    }
  }
}

async function restore(file: string, captured: string): Promise<void> {
  try {
    await link(captured, file);
    await unlink(captured);
  } catch {
    // Never replace a concurrently saved public note, nor discard the captured original.
    const present = await lstat(file).catch(() => undefined);
    throw new DeviceRefused(
      "changed",
      present
        ? `The note changed. Its current save was kept; a recovery copy is at ${captured}.`
        : `Atlas couldn't restore the note. Recover it from ${captured} before retrying.`,
    );
  }
}
