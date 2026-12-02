// New note and transaction files receive bytes only through a checked, exclusively opened handle.
import { constants } from "node:fs";
import { lstat, open, realpath, unlink } from "node:fs/promises";
import { DeviceRefused } from "../device/asks";
import { sameFile } from "./vault";

/** Refuse changed ancestors before writing; discard only this handle's empty file on refusal. */
export async function createChecked(
  path: string,
  text: string,
  mode: number,
  validate: () => Promise<void>,
): Promise<void> {
  const file = await open(
    path,
    constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | (constants.O_NOFOLLOW ?? 0),
    mode,
  );
  let written = false;
  try {
    const info = await file.stat();
    const canonical = await realpath(path);
    if (!info.isFile() || !sameFile(info, await lstat(canonical)))
      throw new DeviceRefused("changed", "The note's location changed while opening. Try again.");
    await validate();
    await file.writeFile(text, "utf8");
    written = true;
  } finally {
    if (!written) {
      // Resolve the opened pathname even if its ancestor became a symlink. Never remove another file.
      const canonical = await realpath(path).catch(() => undefined);
      if (canonical) {
        const present = await lstat(canonical).catch(() => undefined);
        if (present && sameFile(await file.stat(), present))
          await unlink(canonical).catch(() => undefined);
      }
    }
    await file.close();
  }
}
