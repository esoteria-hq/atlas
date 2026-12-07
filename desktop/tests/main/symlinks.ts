// Windows lets a program make a symlink only when it runs elevated, as GitHub's runner does, or
// with Developer Mode on: for anyone else it refuses with EPERM. A test that makes one skips there
// (`it.skipIf(SYMLINKS_REFUSED)`), and runs wherever a link can be made.
import { mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { errorCode } from "../../src/shared/narrow";

function linksRefused(): boolean {
  if (process.platform !== "win32") return false;
  const folder = mkdtempSync(join(tmpdir(), "atlas-symlink-"));
  try {
    writeFileSync(join(folder, "target"), "");
    symlinkSync(join(folder, "target"), join(folder, "link"));
    return false;
  } catch (error) {
    if (errorCode(error) === "EPERM") return true;
    throw error;
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

export const SYMLINKS_REFUSED = linksRefused();
