// Recover an interrupted note publication on demand, keeping any newer public note untouched.
import { link, lstat, readdir, readFile, unlink } from "node:fs/promises";
import { join } from "node:path";
import { DeviceRefused } from "../device/asks";
import { isRecord } from "../../shared/narrow";

const JOURNAL = /^\.atlas-[a-f0-9-]{36}\.tmp\.journal$/;

/** Restore only an absent public name; existing names and their recovery copies are preserved. */
export async function recoverNotes(folder: string): Promise<void> {
  for (const journal of (await readdir(folder)).filter((name) => JOURNAL.test(name))) {
    const marker = join(folder, journal);
    const info = await lstat(marker);
    if (!info.isFile() || info.isSymbolicLink() || info.size > 4096) continue;
    let target: unknown;
    try {
      target = JSON.parse(await readFile(marker, "utf8"));
    } catch {
      continue;
    }
    if (
      typeof target !== "string" ||
      !target.toLowerCase().endsWith(".md") ||
      /[\\/:]/.test(target) ||
      target.startsWith(".") ||
      target.includes("\0")
    )
      continue;
    const staged = marker.slice(0, -".journal".length);
    const captured = staged + ".original";
    const original = await lstat(captured).catch(() => undefined);
    if (!original) {
      await unlink(marker).catch(() => undefined);
      continue;
    }
    if (!original.isFile() || original.isSymbolicLink())
      throw new DeviceRefused("changed", "An interrupted note edit needs manual recovery.");
    try {
      await link(captured, join(folder, target));
    } catch (error) {
      if (isRecord(error) && error.code === "EEXIST") continue;
      throw new DeviceRefused("changed", `Recover the interrupted note from ${captured}.`);
    }
    await unlink(captured);
    await unlink(marker);
    await unlink(staged).catch(() => undefined);
  }
}
